# Unity Demo

目标版本：Unity 2022.3 LTS。Unity 不保存 API Key，也不直接访问模型；所有模型调用都经过本机 FastAPI。

## 运行

1. Unity Hub 选择 **Add project from disk**，打开本目录。
2. 打开 `Assets/Scenes/MatPlotAgentDemo.unity`。
3. 启动 Python FastAPI 后端。
4. 点击 Unity Play。
5. `DemoBootstrap.cs` 会自动创建完整 Canvas、Prompt/Data Path 输入框、按钮、状态、进度、图片、代码和日志 UI，并完成事件绑定。
6. 输入绘图要求与数据文件完整路径，点击 Generate。

后端默认地址为 `http://127.0.0.1:8000`。第一版不依赖文件选择插件，Windows 路径示例：`C:\data\sample.csv`。

如需自定义界面，可将运行时 UI 改为场景预制体，再调用 `MatPlotAgentClient.Configure()` 绑定组件。完整后端与 API 说明见 `../docs/unity_integration.md`。
