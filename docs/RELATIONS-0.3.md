# Subject & Point Tracking 0.3

新增目标关系分析，使用已有手动选框或追踪结果的蒙版边界框。
Based on RelateAnything by Maëlic Neau: https://github.com/Maelic/RelateAnything

## 使用

在同一参考帧为至少两个目标画框（或打开多目标结果），点击「分析当前目标关系」。
结果显示空间和动作关系，点击主体/客体按钮选中目标；选择不会修改蒙版。
可切换关系词、调整阈值、保存带帧号和目标 ID 的 JSON。自定义词必须包含在该模型的 predicate bank 中。
关系模型接收边界框，ONNX 模式不直接接收原尺寸蒙版，蒙版边界仍由 SAM 决定。
只分析当前帧，不据此自动恢复遮挡身份、跨镜头追踪或声称追踪精度提高。

键盘左右方向键切换帧，Shift 加方向键移动 10 帧；时间滑块合并快速输入。
视频预览支持 HTTP 字节范围读取，可以拖动定位，后台分块传输，不将整段视频读入内存。

## 资源和质量

- 关系模块独立使用 `.venv-relations` 和官方 FP32 ONNX 图，通过 CPU 四线程运行。
  原 `.venv` / ROCm / SAM / CoTracker / LocateAnything 依赖不升级。
- 原尺寸参考帧使用 PNG 无损缓存，最多 96 帧 / 512 MiB；源标识改变或缓存 SHA256 不符时重新解码。
- 模型按需加载，120 秒无请求后退出；同一帧、选框和词库的原始输出复用。
  阈值、top-k、目标名称只影响显示与解码，不重跑模型。原始输出最多缓存 64 组。
- 复核轨迹索引只保留字节偏移，避免每次拖动帧都解析全片 JSONL。
- 新分析保存独立 task，不写入已有 tracks、蒙版或源视频。关系分数不是身份置信度或蒙版质量。
- UI 前后端均绑定参考帧及目标标注，已切帧或改标注的返回值不会显示在新画面上。

## 验证

`tests/check_relations.py` 使用现存苹果样例进行真实 ONNX 推理、缓存复用、输入拒绝、索引一致性检查。
`tests/check_relation_http.py` 验证无损帧复用、视频字节范围及范围错误。
`tests/relations_browser.py` 验证点击选择、下载、阈值复用、帧缓存、撤销重做、移动宽度和过期结果丢弃。
`tests/check_contract.py` 验证原有 MCP 与新增两项关系接口。
运行证据在 `docs/relations-*-validation.json`；计时仅针对记录中的样例和设备。

## 上游与许可

代码固定为 `06766fdf56752ca535fc9b971fca99ce563676d0`；
ViT-S+ 模型固定为 `maelic/relsgg-vits16plus@2db90096be5217bdc7a9003c042950f45723d105`。
保留上游 AGPL-3.0-only LICENSE、NOTICE、THIRD_PARTY_NOTICES。
工作台提供完整修改版代码下载，模型另按其模型卡与 DINOv3 条款使用。
本次是本机部署；商业发布须按这些条款处理，不能将其表述为无许可限制。

CLI: `launch.py relations --request FILE` 与 `launch.py relation-status TASK_ID`。
MCP: `analyse_target_relations` 与 `get_relation_status`。
回滚执行部署记录中的 `rollback.ps1`，只恢复本次改变的文件，模型和任务结果保留。
