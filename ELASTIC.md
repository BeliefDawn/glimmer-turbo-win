# Elastic VRAM alpha

This fork targets Muse Glimmer 1.5 30B INT4 with DFlash-2 on one CUDA GPU and one slot. The Elastic experiments were tested on Windows with an RTX 3080 20 GiB (SM 86), CUDA 13.1 and VS 2022 Build Tools. 512K is a validated configuration on that 20 GiB card, not a universal context limit; larger GPUs may use the upstream 1M/2M presets, subject to independent validation of VRAM, accuracy and performance. Use a dedicated test instance. [中文](README.zh-CN.md)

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
  -c 524288 -np 1 -b 512 -ub 512 --prefill-batch-size 512 --fit off --flash-attn on --jinja `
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

The Windows launcher defaults W8A8 prefill to off across presets. With `-Mode 512k`, batch, microbatch and prefill limit default to 512. Set `LLAMA_ARG_BATCH=256` for more VRAM headroom near the context limit. Batch 512 has not been validated at a nearly full window. An explicit `GLIMMER_PREFILL_W8A8_MIN_M` wins. The standalone server and Linux launcher retain their own defaults.

| Option | Default | Meaning |
|---|---|---|
| `--kv-vram-dynamic full\|auto\|N` | `full` | Static, 32768 initial rows, or a positive floor rounded up to 512 rows |
| `--mmproj-evict-draft off\|auto\|on` | `auto` | Keep, decide per encode batch, or force eviction. A bare flag means `on`. |
| `--mmproj-draft-min-free` | 3072 MiB | Auto evicts below this level after releasing text scratch |
| `--mmproj-media-min-free` | 1920 MiB | Auto requires this much free VRAM for media, even after eviction |

Auto keeps the draft only above or at both thresholds. `on` bypasses the media floor. These are heuristics for the tested workload, not size estimates for arbitrary images. Explicitly select `full` and `off` to bypass both features. For a binary rollback restore the entire original build.

## Memory and safety

The Windows build applies seventeen upstream v0.8.3 patches first, then six files in `patches/elastic/` in order. Elastic 08 provides fixed-address CUDA VMM buffers. Elastic 09 connects the model and KV lifecycle. Elastic 10 adds server controls while preserving the upstream GPU-only projector guard. Elastic 11 splits admission thresholds and adds diagnostics. The Linux build skips these patches.

Elastic 12: `GLIMMER_SPEC_SOLO_ADAPT=1` opts into single-slot DFlash tree adaptation with `SPEC_TREE_N=32` and suffix V5. Over 16 eligible verification rounds, at most 20 accepted draft tokens selects 16 nodes and a suffix cap of 15. At least 26 restores the original budget. Replay rounds are excluded. The upstream multi-slot control is independent. Compare performance on your workload before enabling.

Elastic 13: set `GLIMMER_VISION_CACHE` to a private writable directory to reuse Muse 1.5 FP32 vision outputs on Windows. The key includes the projector digest and ordered preprocessed image batch. Different batching can miss. Hits skip vision encoding but still require target prefill. The per-directory soft cap is 8 GiB; existing files are never evicted. Store only on a trusted local volume: embeddings are sensitive and unencrypted. Leave unset to disable.

* Only uniform, non-transposed, single-device global Q8_0 K/V tensors are eligible. SWA and draft KV stay static. Look for `elastic KV: active`, `mapped=` and `partial trim`. Unsupported layouts can fall back to full allocation. Initialization can fail if a supported GPU cannot reserve or map memory.
* Growth uses 32768-row steps with a 256 MiB free-memory check. At a request boundary, the server protects the highest live physical row, pending prompt and 8192 rows of headroom. It returns whole mappings only if at least 65536 rows can be reclaimed. Clearing the entire slot returns to the floor. Restores grow in steps. GPU synchronization can introduce pauses.
* In the tested 512K configuration, logical global KV is 3536 MiB. Padding and alignment reserve 3588 MiB of virtual space. Physical backing starts at 260 MiB for 32K. Capacity-based planning can still show the reserved size. Read the `mapped=` logs for physical allocations.
* The first eviction snapshots immutable draft weights into pageable host memory. This needs about 1680 MiB in addition to a 12 GiB available-RAM reserve. The snapshot lives until model unload. No background weight synchronization runs. Reload the model if weights change.
* GPU growth can fail under contention. A failed decode may clear the slot. If the draft cannot be restored the process aborts to avoid decoding from a partially restored model. There is no automatic restart in this patch. Do not rely on this branch for unattended service.

## Measurement notes

### v0.8.1 experiments

When the upstream DFlash controller is active, it takes priority over the optional Elastic solo tree controller.

The 512K single-GPU and 1M dual-GPU smoke tests used Q8 KV, HiDraft and fixed drafting. Both retrieved an early identifier on prefix reuse and described the shapes and colors in 1024- and 2048-square images. Each text run processed 16,416 new tokens and generated 512. This does not establish near-capacity stability or a speedup.

### v0.7.5 experiments

The Windows 512K preset keeps the 4096-token image cap and defaults to HiDraft with a 2048 MiB host budget when drafting. With prompt KV cleared between requests, a synthetic 1024-square image produced 1369 visual tokens. The FP32 payload was 36,448,256 bytes. In a fresh process the original image hit the disk cache, changing one shape's color caused a miss, and both images hit on repeat. The changed image took 2.922 s on miss and 1.406 s on hit in the same process. This measures one synthetic case, not OCR quality. Single-slot adaptation changed the tree budget but showed no material gain in one 768-token run each of prose, identifiers and Python generation.

Separate dual-GPU smoke test (not the stock `1m` preset): RTX 4070 Ti SUPER followed by RTX 3080 20 GiB, layer split 35:65, 1,048,576 context, one slot, full static Q8 global and SWA KV, batch/ubatch/prefill 512, DFlash on the second GPU, projector on the first GPU, 4096 image cap, HiDraft on, W8A8, adaptive drafting, vision cache and both swap modes off. A 2048-square image left 3287/3295 MiB free at sampled minima. The text probe processed 16,416 new tokens and generated 512 (8.641 s to first output, 11.641 s total). This was not a near-full-window run or a guarantee of peak memory headroom.

### v0.7.4-based Windows build

43 repository tests and the hygiene check passed. The 512K-configured, single-slot API passed the prefix trim, disk restore, regrowth and five-image guard test at batch 256 (3400 MiB eviction threshold). This build was not rerun to a full 512K input. The UI build fell back from `b0` to `latest`, verified the archive and embedded 301 assets. Only API behavior was validated.

RTX 3080 20 GiB, same INT4 model and Q8 caches as above. Set `-b`, `-ub` and `--prefill-batch-size` together. W8 column is `GLIMMER_PREFILL_W8A8_MIN_M` (384 MiB budget). Each text cell is the median of three uncached requests after warmup. Rates are prompt tokens/s; wall time includes generation. No separate first-token measurement. Free VRAM was sampled after 4269-token requests, not at peak allocation. Vision is one five-image request per configuration.

| Batch | W8 | 1073 tokens/s rate | 4269 tokens/s rate | 4269 wall (s) | Free (MiB) | Vision (s) |
|---:|---:|---:|---:|---:|---:|---:|
| 256 | 0 | 1595.6 | 1684.9 | 2.766 | 4152 | 9.375 |
| 512 | 0 | 1713.7 | 1823.3 | 2.578 | 3838 | 9.156 |
| 1024 | 0 | 1725.1 | 1861.6 | 2.547 | 3196 | 12.657 |
| 1024 | 768 | 1600.2 | 1827.4 | 2.578 | 2942 | 12.594 |

### Earlier baseline

The previous v0.6.0-based Elastic build completed a 523904-token input with 144 output tokens and retrieved the early code. A near-full five-image request passed with the default 3072/1920 MiB thresholds; the lowest external free-memory sample was 567 MiB. After clearing, growing and shortening the prompt, capacity dropped from 163840 to 65536 rows with 39939 cached tokens. These measurements cover the API, not the embedded UI.

Window tests use a repeated filler, an early verification code and incremental prefix reuse. Check `prompt_tokens`, cache hits and `finish_reason` separately. The synthetic test is not a quality evaluation. Media tests repeat one 1024-square RGB image five times. Timings include generation; they are not time to first token. GPU sampling can miss transient peaks.

See [NOTICE.md](NOTICE.md) for credits and licensing.
