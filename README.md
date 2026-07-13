# PlotAgent Studio

> 本项目基于 [MatPlotAgent-fixed](https://github.com/cyt2023/MatplotAgent-fixed) 开发。原始研究项目为 [THUNLP/MatPlotAgent](https://github.com/thunlp/MatPlotAgent)，对应论文为 [MatPlotAgent: Method and Evaluation for LLM-Based Agentic Scientific Data Visualization](https://arxiv.org/abs/2402.11453)。

PlotAgent Studio 是一个面向 Unity/VR 的 AI 数据可视化 Demo。用户在三维世界中的悬浮面板输入自然语言绘图要求并指定 CSV、JSON 或 Excel 数据文件，Python 后端调用大模型生成和执行 Matplotlib 代码，完成错误修复、图片检查、候选结果比较与退化回滚，最后将图片、代码和日志返回 Unity 展示。

## Unity 展示效果

![PlotAgent Studio 三维世界悬浮面板](docs/images/unity-world-panel.png)

上图是当前 World Space 版本：可视化面板悬浮在 Unity 三维场景中，而不是覆盖在屏幕上的二维 UI。面板可以继续显示模型生成的图片、Python 代码、运行日志与比较状态。

当前版本已将界面由屏幕覆盖模式升级为 `WorldSpace Canvas`：面板悬浮在带透视相机、地面、灯光和空间参照物的三维场景中。二维图表仍以清晰纹理显示在面板上，后续可将面板挂接到 XR Rig，或与点云、时空立方体等三维可视化共同放置。

桌面预览操作：

- 按住鼠标右键拖动：围绕悬浮面板改变观察方向；
- 鼠标滚轮：靠近或远离面板；
- 鼠标左键：输入 Prompt、选择输入框和点击按钮。

Unity 界面包含：

- 绘图要求输入框；
- 数据文件路径输入框；
- Generate 和 Reset 按钮；
- 后端任务阶段与进度；
- Initial、Candidate、Final 图片切换；
- 最终 Python 代码；
- 后端运行日志；
- `comparison_status`、`review_skipped` 和 `rollback_used` 状态。

Unity 本身不执行模型生成的 Python，也不直接访问模型 API。它只负责三维空间中的交互、上传请求、轮询状态和显示结果，所有模型调用与代码执行都位于本机 FastAPI 后端。

```text
Unity UI
   │  multipart/form-data
   ▼
FastAPI 后端
   │
   ▼
PlotAgent Runner
   ├─ 生成 Matplotlib 代码
   ├─ 执行与自动修复
   ├─ 视觉检查与图片比较
   └─ 回滚并生成 final.png
   │
   ▼
Unity 显示图片、代码、日志和比较状态
```

## 快速开始

### 1. 安装 Python 依赖

推荐使用 Python 3.10 或更高版本：

```powershell
python -m pip install -r requirements-local.txt
```

### 2. 配置千问模型

复制 `.env.example` 中的配置，或在 PowerShell 中设置：

```powershell
$env:DASHSCOPE_API_KEY="your-dashscope-key"
$env:MATPLOT_PROVIDER="qwen"
$env:MATPLOT_MODEL="qwen-vl-max"
$env:MATPLOT_VISION_MODEL="qwen-vl-max"
```

不要将真实 API Key 写入源码或提交到 GitHub。

### 3. 启动 FastAPI 后端

在仓库根目录运行：

```powershell
python -m uvicorn api_server:app --host 127.0.0.1 --port 8000
```

浏览器访问以下地址检查后端：

```text
http://127.0.0.1:8000/health
```

正常响应：

```json
{"status":"ok","service":"MatPlotAgent-fixed"}
```

### 4. 打开 Unity Demo

1. 打开 Unity Hub；
2. 选择 `unity_demo` 文件夹；
3. 使用 Unity `2022.3.62f3 LTS` 或兼容的 2022.3 LTS 版本；
4. 打开 `Assets/Scenes/MatPlotAgentDemo.unity`；
5. 点击 Play；
6. 输入 Prompt 和数据文件绝对路径；
7. 点击 Generate，等待后端完成任务。

界面由 `DemoBootstrap.cs` 在运行时自动创建，不需要手工绑定 Canvas 组件。

## 推荐测试

Prompt：

```text
Draw a histogram of the amount column and mark Q1, median, and Q3 with vertical dashed lines. Add a title, axis labels, legend, and grid.
```

数据文件：

```text
<仓库目录>\benchmark_data\data\76\data.csv
```

生成成功后，Unity 右侧会显示最终直方图，下方会显示最终 Python 代码和运行日志。

## Unity 端实现

主要脚本位于 `unity_demo/Assets/Scripts/`：

| 文件 | 作用 |
|---|---|
| `DemoBootstrap.cs` | 自动创建界面并绑定所有组件 |
| `MatPlotAgentClient.cs` | 检查后端、上传数据、轮询任务、下载图片/代码/日志 |
| `FilePickerController.cs` | 数据路径输入辅助 |
| `LoadingSpinner.cs` | 加载动画组件 |

图片通过 `UnityWebRequestTexture.GetTexture` 下载并转换成 `Texture2D`，随后显示在 `RawImage` 中。Initial、Candidate 和 Final 按钮分别请求不同阶段的图片。

## 状态说明

- `comparison: unchanged`：候选图片与初始图片的 SHA-256 完全一致；
- `review skipped: True`：图片完全一致，因此跳过额外视觉评审；
- `rollback: True`：候选结果无效或变差，最终回退到初始结果；
- `rollback: False`：最终结果无需回滚。

## API 接口

| 方法 | 地址 | 作用 |
|---|---|---|
| GET | `/health` | 检查服务状态 |
| POST | `/jobs` | 上传 Prompt 和数据文件 |
| GET | `/jobs/{job_id}` | 查询任务阶段和进度 |
| GET | `/jobs/{job_id}/image` | 下载最终图片 |
| GET | `/jobs/{job_id}/initial-image` | 下载初始图片 |
| GET | `/jobs/{job_id}/candidate-image` | 下载候选图片 |
| GET | `/jobs/{job_id}/code` | 下载最终 Python 代码 |
| GET | `/jobs/{job_id}/log` | 下载运行日志 |
| GET | `/jobs/{job_id}/result` | 获取结构化结果 |

## 命令行运行

不使用 Unity 时仍可直接运行：

```powershell
python local_run.py --example 76 --workspace workspace\example_76
```

自定义数据：

```powershell
python local_run.py `
  --prompt "Draw a line chart with title, labels and legend." `
  --data C:\path\to\data.csv `
  --workspace workspace\my_plot
```

## 测试

Python 测试不会调用真实外部模型：

```powershell
python -m pytest tests -q -p no:cacheprovider
python -m py_compile local_run.py api_server.py matplotagent_fixed\runner.py
```

## 目录结构

```text
PlotAgent-Studio/
├─ api_server.py
├─ local_run.py
├─ matplotagent_fixed/
│  └─ runner.py
├─ unity_demo/
│  ├─ Assets/
│  ├─ Packages/
│  └─ ProjectSettings/
├─ tests/
├─ docs/
└─ benchmark_data/
```

更完整的接口、Windows 路径与 Unity 组件说明见 [Unity/FastAPI 集成文档](docs/unity_integration.md)。

## 当前限制

- 后端会执行模型生成的 Python 代码，建议仅处理可信数据和提示词；
- 当前任务保存在本机内存和输出目录中，服务重启后不会恢复任务队列；
- Unity 当前负责静态图片展示，不会把 Python 绘图代码转换成 Unity C#；
- 运行时间和费用取决于模型服务、数据规模及视觉检查次数。
