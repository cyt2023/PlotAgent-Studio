# Unity World-Space Demo

目标版本：Unity 2022.3 LTS。

该项目是本机 FastAPI 服务的三维客户端。运行时会自动创建透视相机、灯光、地面、空间参照物，以及一个位于三维世界中的半透明悬浮 Canvas。Unity 不保存 API Key，也不直接调用模型；所有模型访问与 Python 代码执行均位于后端。

## 运行

1. 在 Unity Hub 中选择 **Add project from disk**，打开本目录；
2. 打开 `Assets/Scenes/MatPlotAgentDemo.unity`；
3. 在仓库根目录启动 FastAPI；
4. 点击 Unity Play；
5. `DemoBootstrap.cs` 会创建完整的三维环境和 World Space UI；
6. 输入绘图要求和数据文件绝对路径，点击 Generate。

后端默认地址为 `http://127.0.0.1:8000`。

当前桌面预览通过 Unity EventSystem 使用鼠标操作。面板已经采用 `WorldSpace Canvas`，因此后续可以将它挂接到 XR Rig，或增加 XR Ray Interactor，而不需要修改 Python/FastAPI 工作流。

桌面预览相机操作：

- 按住鼠标右键拖动：围绕悬浮面板观察；
- 鼠标滚轮：靠近或远离面板；
- 相机距离和俯仰角均有限制，避免穿过面板或发生翻转。

完整接口和配置说明见 `../docs/unity_integration.md`。
