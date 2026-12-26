# Elastic VRAM alpha

This fork targets Muse Glimmer 1.5 30B INT4 with DFlash-2 on one CUDA GPU and one slot. It was tested on Windows with an RTX 3080 20 GiB (SM 86), CUDA 13.1 and VS 2022 Build Tools. Use a dedicated test instance. [中文](README.zh-CN.md)

## Build and run

Use PowerShell 7, Git, tar, curl, VS 2022 Desktop C++ with CMake/Ninja and a CUDA Toolkit with the NVML development header. Start in a fresh checkout of `elastic-vram`. The build verifies the pinned archive and patch hashes. If `nvml.h` is outside the compiler search path, append `-NvmlHeader` and the file path to the build command. Set `-CudaHome` if necessary. Keep the EXE and DLLs from the same build: `llama_context_params` changed.

```powershell
pwsh -File scripts/build.ps1 -Arch 86 -Jobs 8
```

Set `GLIMMER_MODEL`, `GLIMMER_DRAFT` and `GLIMMER_MMPROJ` to your local official target, DFlash-2 and projector GGUF paths. Use the intended GPU index. This serves an unauthenticated loopback endpoint; use it only on a trusted machine.

```powershell
$env:CUDA_VISIBLE_DEVICES = '0'
$env:GGML_CUDA_U4_BITS = '16'
$env:GLIMMER_PREFILL_W8A8_MIN_M = '0'
$env:GLIMMER_HIDRAFT = '0'
$env:GLIMMER_Q8_ATTN = '1'
$env:GLIMMER_Q8_SWA_PREFILL = '1'
$env:GLIMMER_MASK_FREE = '1'
$env:GLIMMER_TREE_MASK_FREE = '1'
$env:GLIMMER_PINNED_CACHE_MB = '2048'
$env:SPEC_TREE_N = '32'
$env:SPEC_TREE_GROW = '0.01,0.5,0.8'
$env:SPEC_TREE_SFX = '1'
& .\llama.cpp\build\bin\llama-server.exe `
  -m $env:GLIMMER_MODEL -md $env:GLIMMER_DRAFT --mmproj $env:GLIMMER_MMPROJ `
  --device CUDA0 --device-draft CUDA0 -ngl 999 -ngld 999 --spec-type draft-dflash --spec-draft-n-max 15 `
  -c 524288 -np 1 -b 256 -ub 256 --fit off --flash-attn on --jinja `
  --cache-type-k q8_0 --cache-type-v q8_0 --cache-type-k-swa q8_0 --cache-type-v-swa q8_0 `
  --kv-vram-dynamic auto --mmproj-vram-swap --mmproj-evict-draft auto --image-max-tokens 1024 `
  --reasoning-budget 128 --cache-ram 4096 --timeout 5400 -lv 4 `
  --alias elastic-test --host 127.0.0.1 --port 8099
```

In a second shell, use the standard-library probe. It generates a synthetic PNG and sends requests only to loopback. For an authenticated server it accepts `ELASTIC_TEST_KEY` from the environment. Use a fresh instance per mode. Window mode can occupy the device for many minutes.

```powershell
uv run --no-project scripts/elastic_probe.py --port 8099 --mode smoke
uv run --no-project scripts/elastic_probe.py --port 8099 --mode trim
uv run --no-project scripts/elastic_probe.py --port 8099 --mode window
```

## Controls

| Option | Default | Meaning |
|---|---|---|
| `--kv-vram-dynamic full\|auto\|N` | `full` | Static, 32768 initial rows, or a positive floor rounded up to 512 rows |
| `--mmproj-evict-draft off\|auto\|on` | `auto` | Keep, decide per encode batch, or force eviction. A bare flag means `on`. |
| `--mmproj-draft-min-free` | 3072 MiB | Auto evicts below this level after releasing text scratch |
| `--mmproj-media-min-free` | 1920 MiB | Auto requires this much free VRAM for media, even after eviction |

Auto keeps the draft only above or at both thresholds. `on` bypasses the media floor. These are heuristics for the tested workload, not size estimates for arbitrary images. Explicitly select `full` and `off` to bypass both features. For a binary rollback restore the entire original build.

## Memory and safety

Patch 08 provides fixed-address CUDA VMM buffers. Patch 09 connects the model and KV lifecycle. Patch 10 adds server controls. Patch 11 splits admission thresholds and adds diagnostics. All four are required in order.

* Only uniform, non-transposed, single-device global Q8_0 K/V tensors are eligible. SWA and draft KV stay static. Look for `elastic KV: active`, `mapped=` and `partial trim`. Unsupported layouts can fall back to full allocation. Initialization can fail if a supported GPU cannot reserve or map memory.
* Growth uses 32768-row steps with a 256 MiB free-memory check. At a request boundary, the server protects the highest live physical row, pending prompt and 8192 rows of headroom. It returns whole mappings only if at least 65536 rows can be reclaimed. Clearing the entire slot returns to the floor. Restores grow in steps. GPU synchronization can introduce pauses.
* At 512K, logical global KV is 3536 MiB. Padding and alignment reserve 3588 MiB of virtual space. Physical backing starts at 260 MiB for 32K. Capacity-based planning can still show the reserved size. Read the `mapped=` logs for physical allocations.
* The first eviction snapshots immutable draft weights into pageable host memory. This needs about 1680 MiB in addition to a 12 GiB available-RAM reserve. The snapshot lives until model unload. No background weight synchronization runs. Reload the model if weights change.
* GPU growth can fail under contention. A failed decode may clear the slot. If the draft cannot be restored the process aborts to avoid decoding from a partially restored model. There is no automatic restart in this patch. Do not rely on this branch for unattended service.

## Measurement notes

The clean SM 86 build passed 32 repository tests and a loopback smoke test (five images, 5300 input tokens, 9.33 s; follow-up text, 0.19 s). The earlier trim build reclaimed 416 MiB per transition (128K to 64K and 96K to 32K), retaining 39928 and 15928 cached tokens respectively. The final 512K regression with the split defaults was still running at initial publication. The API was tested; the embedded web UI was not verified.

Window tests use a repeated filler, an early verification code and incremental prefix reuse. Check `prompt_tokens`, cache hits and `finish_reason` separately. The synthetic test is not a quality evaluation. Media tests repeat one 1024-square RGB image five times. Timings include generation; they are not time to first token. GPU sampling can miss transient peaks.

See [NOTICE.md](NOTICE.md) for credits and licensing.
