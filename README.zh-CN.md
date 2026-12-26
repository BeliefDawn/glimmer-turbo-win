# Glimmer Turbo Win：弹性显存实验分支

基于 [ApatheticMioz/glimmer-turbo-win v0.6.0](https://github.com/ApatheticMioz/glimmer-turbo-win/tree/v0.6.0)。面向 Windows、单张 CUDA 显卡、单 slot 的 Muse Glimmer 1.5 30B INT4 + DFlash-2。此分支仅提供源码补丁，上游发布的二进制不含这些改动。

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

## 限制

干净构建已通过 32 项仓库测试及五图、后续文本请求。此前缩容版两次各回收 416 MiB，分别保留 39928 和 15928 个前缀 token。首次公开时，新默认阈值下的 512K 回归仍在进行，未验证内置网页界面。

512K 是上下文上限，能否填满取决于实时显存。测试用重复文本和五张相同的合成图，不能代表任意真实任务。阈值需结合图像大小和其他显存负载调整。强制 `on` 跳过媒体最低余量检查。扩容失败可能清空当前 slot；草稿恢复失败会终止进程，补丁不负责自动重启。请先在隔离实例验证。

使用 `--kv-vram-dynamic full --mmproj-evict-draft off` 关闭这两项功能。完整回退需恢复原版整套二进制。参见[测试记录](ELASTIC.md#measurement-notes)和[来源及许可](NOTICE.md)。
