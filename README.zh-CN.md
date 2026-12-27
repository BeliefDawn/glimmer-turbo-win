# Glimmer Turbo Win：弹性显存实验分支

基于 [ApatheticMioz/glimmer-turbo-win v0.8.0](https://github.com/ApatheticMioz/glimmer-turbo-win/tree/v0.8.0)。面向 Windows、单张 CUDA 显卡、单 slot 的 Muse Glimmer 1.5 30B INT4 + DFlash-2。此分支仅提供源码补丁，上游发布的二进制不含这些改动。

## 构建和使用

在全新 `elastic-vram` 检出目录中，用 PowerShell 7 运行 `pwsh -File scripts/build.ps1 -Arch 86`。测试环境为 VS 2022 C++ Build Tools、CMake、Ninja、CUDA 13.1 和 RTX 3080 20 GiB。若缺少 `nvml.h`，用 `-NvmlHeader` 指定 NVIDIA 提供的头文件。不要混用不同版本的 EXE、DLL 或绑定。

参见[完整启动命令及测试方法](ELASTIC.md#build-and-run)。模型和投影器需按原许可自行准备。仅在可信机器的本地回环接口运行示例。

| 参数 | 行为 |
|---|---|
| `--kv-vram-dynamic auto` | 全局 Q8 KV 初始 32K 行，每次增长 32K。默认 `full` 静态分配，也可指定初始行数。 |
| `--mmproj-vram-swap` | 视觉编码时按需加载投影器。 |
| `--mmproj-evict-draft auto` | 每批视觉编码前根据可用显存决定是否换出草稿。默认 `auto`，裸开关为 `on`，`off` 禁用。 |
| `--mmproj-draft-min-free 3072` | 可用显存低于该值时尝试换出，单位 MiB。 |
| `--mmproj-media-min-free 1920` | Auto 换出后仍低于该值时拒绝该批媒体，单位 MiB。 |

仅对受支持的全局 KV 启用动态映射，SWA 和草稿 KV 保持原有分配。新请求匹配前缀后，保护现有有效行和待输入内容，额外留 8192 行。能回收至少 64K 行时释放尾部，完全清空则回到初始容量。`-lv 4` 日志中 `mapped=` 表示实际映射量，`reserved=` 表示虚拟地址预留量。

首次换出保留约 1.64 GiB 的只读草稿权重主存副本，另需保留 12 GiB 可用物理内存。后续换出不再重复从 GPU 复制权重。恢复时仍需主机到 GPU 的传输。权重变化后应重新加载模型。

## v0.8.0 可选实验

上游 DFlash 自适应控制器生效时，Elastic 单流树预算调整自动停用。

512K 预设的单图上限保持 4096，带草稿时默认启用 HiDraft（2048 MiB 主机页）。以下两个开关默认关闭：

- `GLIMMER_SPEC_SOLO_ADAPT=1`：单槽 DFlash、32 节点树、后缀 V5 的自适应预算。每 16 个有效验证轮次统计接受量，合计不超过 20 时降到 16 节点，达到 26 时恢复。三组短测未见明显提速。
- `GLIMMER_VISION_CACHE`：指定可信的本地私有目录，按投影器摘要和预处理后的有序图片批次缓存 FP32 向量。命中仍需主模型预填充。目录软上限 8 GiB，无自动淘汰，文件未加密。清除环境变量可禁用。

双卡 1M 使用独立的静态 Q8 配置；[实验结果](ELASTIC.md#measurement-notes)不改变上游 `1m` 预设。

## 限制

Windows 启动脚本默认关闭 W8A8，`-Mode 512k` 的批次、微批次和预填充上限均为 512。4269 token 输入下，Batch 512 的预填充中位数比 256 快 8.2%，请求后可用显存少 314 MiB。512 尚未验证近满窗口，显存紧张时可设置 `$env:LLAMA_ARG_BATCH='256'`。此前 Batch 256 通过部分缩容、磁盘恢复、重新扩容及五图换出测试。构建已校验备用网页包并嵌入 301 个资源，未验证网页交互。详见[实测数据](ELASTIC.md#measurement-notes)。

Windows 构建在上游 15 个补丁后依次应用 `patches/elastic/` 内的 6 个补丁，Linux 脚本未接入。此前基于 v0.6.0 的实验版已用默认双阈值通过 523904 输入、144 输出的检索及近满五图测试，外部采样最低剩余 567 MiB。清空后重新扩容，再从 160K 缩至 64K，保留 39939 个前缀 token。未验证内置网页界面。

512K 是本实验在 Windows、RTX 3080 20 GiB、Meta INT4 和 Q8 KV 配置下验证的最大窗口，不是模型、引擎或其他显卡的通用上限。显存更大的显卡可评估上游 1M/2M 预设，但须单独验证显存、精度和性能；即使配置了更大逻辑容量，实际可用长度仍取决于实时显存。测试用重复文本和五张相同的合成图，不能代表任意真实任务。阈值需结合图像大小和其他显存负载调整。强制 `on` 跳过媒体最低余量检查。扩容失败可能清空当前 slot；草稿恢复失败会终止进程，补丁不负责自动重启。请先在隔离实例验证。

使用 `--kv-vram-dynamic full --mmproj-evict-draft off` 关闭这两项功能。完整回退需恢复原版整套二进制。参见[测试记录](ELASTIC.md#measurement-notes)和[来源及许可](NOTICE.md)。
