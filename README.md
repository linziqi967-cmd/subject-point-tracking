# Subject & Point Tracking ｜ 双人视频抠图与点追踪

**把片名放到人身后。** 看两个人轮流挥手、转身，相机从脸前穿过时，留意手指和字母的前后关系。

[![天台实拍：原片、人物遮挡标题与双目标追踪对比](media/rooftop.gif)](https://raw.githubusercontent.com/linziqi967-cmd/subject-point-tracking/main/media/rooftop.mp4)

**[▶ 天台实拍 · 18 秒 / 1080p](https://raw.githubusercontent.com/linziqi967-cmd/subject-point-tracking/main/media/rooftop.mp4)**　 · 　[框选教程](https://raw.githubusercontent.com/linziqi967-cmd/subject-point-tracking/main/media/walkthrough.mp4)　 · 　[交互说明](docs/RELATIONS-0.3.md)

| 时间 | 画面 | 可以怎么用 |
| --- | --- | --- |
| 00:00 | 从原片扫到片名合成 | 人物保留彩色，背景压暗，把片名放在两层之间。 |
| 00:04 | 两个人分别标成蓝色和橙色 | 检查转身、手臂交叠时，选区有没有串到另一个人身上。 |
| 00:09 | 左侧为原片局部，右侧为两路黑白蒙版 | 白色是选中的区域。看相机经过脸部时，哪些细节被排除。 |
| 00:13 | 回到合成画面 | 对照原片，检查字母有没有盖住前景。 |

这段实拍共 437 帧，使用插件已有的 SAM 2 追踪结果。两人在第 0 帧和第 162 帧都给了框选提示。右侧黑白蒙版直接来自追踪结果。片名、调色、配乐与分屏由后期制作，标题合成另用亮度选区保留相机等深色前景。相机不会自动并入人物蒙版，精细合成时请单独核对。

## 第一次使用

导入视频后，先框住近处的大气球，再新增目标，框住远处的小气球。蓝框和橙框对应两个独立目标。检查边界后，选择追踪方向并启动任务。

![编辑器中分别框选大小两个热气球](media/targets.jpg)

## 安装和启动

源码版面向 Windows、Python 3.12 和名为 Ubuntu-ROCm 的 WSL 环境。需要 Git、兼容的 AMD GPU 与 ROCm 环境。注册前将 .mcp.json 中的 scripts/launch.py 改为你的绝对路径。插件缓存与模型环境分开时，请设置 SPT_ROOT 指向源码根目录。安装脚本会联网下载依赖和第三方代码，包括 CoTracker。请先阅读 [第三方许可](THIRD_PARTY_NOTICES.md)。

    ./scripts/install.ps1
    py -3.12 scripts/prepare_models.py
    py -3.12 scripts/launch.py doctor --tensor-test
    py -3.12 scripts/launch.py ui

浏览器打开 http://127.0.0.1:8765 ，选择视频并在参考帧框选目标。蒙版适合主体分割，发丝和半透明边缘需另行处理。

## 发布范围

不含权重、第三方源码副本、原始测试素材、本机授权及验证记录。默认仅启用 SAM 2。CoTracker 和 LocateAnything 有用途限制。关系分析另需 RelateAnything 依赖。文档和配置中的历史测试状态只描述开发环境。

## 测试

旧版回归脚本中的连续编号是占位符。运行依赖素材或追踪记录的测试前，请换成自己的样片和任务编号。

在已安装项目依赖的 Python 3.12 环境中运行 python tests/check_contract.py，检查 MCP 初始化、工具发现和异常处理。

## 0.3 目标关系与无损交互升级

新增目标关系分析、点击选择、独立 ONNX 环境、无损参考帧复用、流式视频定位。详见 [0.3 使用与验证](docs/RELATIONS-0.3.md)。


## 自然语言定位改进

定位已改为异步任务，支持阶段耗时、取消、重复请求合并、模型复用和内容 hash 绑定的结果缓存。候选先预览，再确认加入当前目标；区间、目标 ID 和双向追踪沿用现有编辑器设置。定位与追踪共用 GPU 文件锁。首次加载仍可能较慢，实测数据与复现方法见 [定位说明](docs/LOCALIZATION.md)，不将缓存命中速度当成模型推理速度。


## 0.2 升级

438 帧 GPU 实测 202.02 秒（原 703.14 秒）；双猫全片 246.05 秒。新增目标名称与八色标注、缩放/平移、选框编辑、撤销重做、双向追踪、局部纠错、异常跳转和蒙版透明度。用法与可复现实测见 [升级记录](docs/UPGRADE.md)。

独立本地追踪插件。不依赖或修改 Resolve、AI Film Studio、AI_Editor。所有原始素材只读。

CPU/GPU 分工：CPU 解码视频、保存帧与缓存、生成预览和导出；GPU 执行模型推理。当前为分阶段处理，同一模型不同时在 CPU 与 GPU 上重复计算。ROCm 使用已验证的 math attention，避免本机 fused attention 导致空蒙版。结果链接的 `?job=任务ID` 可恢复已有视频、标注和结果，不会重新推理。
