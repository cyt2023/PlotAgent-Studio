# FastAPI 与 Unity 集成指南

## 架构

```mermaid
flowchart LR
    U[Unity Demo] -->|multipart POST /jobs| A[FastAPI]
    A -->|ThreadPoolExecutor| R[Python Runner]
    R --> M[OpenAI-compatible model API]
    R --> W[isolated job directory]
    U -->|poll GET /jobs/id| A
    U -->|image/code/log/result| A
```

Unity 不执行 Python、不保存 API Key，也不直接连接阿里云。Python 后端是唯一模型访问方，并负责生成代码、受超时约束地执行、验证 PNG、视觉 refinement、哈希短路、择优和回滚。

## 安装与环境变量

推荐 Python 3.11 或 3.12；当前实现也在本机 Python 3.13 完成 Python 侧检查。

```powershell
python -m pip install -r requirements-local.txt
Copy-Item .env.example .env
```

程序读取系统环境变量，不会自动把 `.env` 内容加载进进程。PowerShell 示例：

```powershell
$env:MATPLOT_PROVIDER="qwen"
$env:DASHSCOPE_API_KEY="你的百炼 Key"
$env:MATPLOT_MODEL="qwen-vl-max"
$env:MATPLOT_VISION_MODEL="qwen-vl-max"
$env:MATPLOT_OUTPUT_ROOT="./api_outputs"
$env:MATPLOT_API_HOST="127.0.0.1"
$env:MATPLOT_API_PORT="8000"
$env:MATPLOT_MAX_UPLOAD_MB="50"
```

不要把 Key 写进 Unity、源码、请求日志或 Git。

## CLI

MatPlotBench：

```powershell
python local_run.py --example 76 --workspace workspace\example_76
```

自定义数据：

```powershell
python local_run.py --prompt "读取 data.csv 并绘制直方图" --data C:\data\data.csv --workspace workspace\custom
```

跳过视觉 refinement：

```powershell
python local_run.py --example 76 --no-visual-refine
```

## 直接调用 Runner

```python
from pathlib import Path
from matplotagent_fixed import run_matplot_agent

result = run_matplot_agent(
    prompt="Draw a histogram of amount.",
    data_path=Path("sample.csv"),
    output_root=Path("api_outputs"),
)
print(result.status, result.final_image)
```

Runner 不依赖 argparse，也不调用 `sys.exit`。错误转换为 `RunResult(status="failed")` 并写入 `result.json`。

## 启动 FastAPI

```powershell
python -m uvicorn api_server:app --host 127.0.0.1 --port 8000
```

或：

```powershell
python api_server.py
```

默认只监听回环地址，不要在没有额外鉴权、隔离和限流时暴露到公网。

健康检查：

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
```

curl：

```bash
curl -X POST "http://127.0.0.1:8000/jobs" \
  -F "prompt=Draw a histogram of the amount column and mark Q1, median and Q3 with vertical lines." \
  -F "data=@sample.csv"
```

PowerShell：

```powershell
curl.exe -X POST "http://127.0.0.1:8000/jobs" `
  -F "prompt=Draw a histogram of the amount column." `
  -F "data=@C:\data\sample.csv"
```

收到 `job_id` 后：

```powershell
Invoke-RestMethod http://127.0.0.1:8000/jobs/JOB_ID
```

## API 表

| 方法 | 路径 | 用途 |
|---|---|---|
| GET | `/health` | 服务健康状态 |
| POST | `/jobs` | 上传 prompt、data、可选 sample_id |
| GET | `/jobs` | 最近50个进程内任务 |
| GET | `/jobs/{id}` | 状态、进度和资源 URL |
| GET | `/jobs/{id}/image` | final.png |
| GET | `/jobs/{id}/initial-image` | initial.png |
| GET | `/jobs/{id}/candidate-image` | refined_candidate.png（如果存在） |
| GET | `/jobs/{id}/code` | final_code.py |
| GET | `/jobs/{id}/log` | run.log |
| GET | `/jobs/{id}/result` | result.json |

上传格式至少支持 `.csv`、`.json`、`.xlsx`。文件名不能包含路径，默认大小上限50 MB。

## 状态含义

`queued → loading_data → generating_code → executing → repairing（可选） → static_check → refining → comparing → reviewing（仅图片不同） → finalizing → completed`

- `comparison_status=unchanged`：SHA-256 完全一致，跳过视觉择优。
- `review_skipped=true`：未调用新旧图评审；可能因为 unchanged、关闭 refinement 或候选无效。
- `rollback_used=true`：候选无效或评审选择 initial，最终图回滚到 initial。
- `invalid_candidate`：候选 PNG 不存在、损坏、为空或尺寸不安全。

## 输出目录

```text
api_outputs/<job_id>/
├── request.json
├── uploaded-data.csv
├── initial_code.py
├── refined_code.py
├── final_code.py
├── initial.png
├── refined_candidate.png
├── final.png
├── visual_feedback.txt
├── selection_review.txt
├── run.log
└── result.json
```

部分可选文件只在相应阶段运行后出现。所有文本使用 UTF-8。

## Unity 打开与绑定

1. 安装 Unity Hub 和 Unity 2022.3 LTS。
2. Add project from disk，选择 `unity_demo/`。
3. 打开 `Assets/Scenes/MatPlotAgentDemo.unity`。
4. 先启动 FastAPI，再进入 Play Mode。
5. `DemoBootstrap.cs` 自动创建 Canvas、TMP 输入/文本、按钮、RawImage、Slider、代码和日志区域，并完成绑定。
6. Prompt 输入绘图要求；Data Path 输入 CSV/JSON/XLSX 的 Windows 完整路径；点击 Generate。
7. Unity 上传文件，每1.5秒轮询状态，完成后下载 final.png、代码和日志。
8. Initial/Candidate/Final 按钮可切换图片；状态区显示 comparison、review skipped 和 rollback。

路径输入无需第三方插件。Windows 路径在 C# 输入框中直接写 `C:\data\sample.csv`；在 PowerShell 字符串中注意引号。后端内部全部使用 `pathlib`/`shutil`，兼容 Windows 与 Linux。

## 常见错误

- **API Key 缺失**：设置 `DASHSCOPE_API_KEY` 或 `OPENAI_API_KEY`，重启后端。
- **后端无法连接**：先访问 `/health`；检查 Unity Backend URL、代理和防火墙。
- **端口占用**：设置 `MATPLOT_API_PORT`，并同步修改 Unity Inspector URL。
- **文件格式不支持**：仅上传 CSV、JSON 或 XLSX。
- **LLM 请求失败**：查看 `run.log` 与 `result.json`，检查额度、模型名和 Base URL。
- **final.png 不存在**：任务通常为 failed；查询 `/jobs/{id}` 的 error。
- **Unity 图片不显示**：确认任务 completed、`/image` 可在浏览器访问、RawImage 已绑定。
- **候选图404**：候选可能未生成或被判无效，这是允许状态。

## 安全与当前限制

生成的 Python 仍会在后端机器执行，虽有独立目录、无 `shell=True`、超时和 PNG 验证，但并非完整安全沙箱。只处理可信 prompt/data；生产环境应使用低权限容器或进程隔离。

线程池任务只保存在当前进程内，重启后可从 `result.json` 恢复已完成任务查询，但不会恢复正在运行的任务。没有用户鉴权、数据库、取消执行、配额管理或跨进程队列。

已使用 Unity 2022.3.62f3 的 Roslyn 引用实际编译 `MatPlotAgentClient.cs`、`DemoBootstrap.cs` 等脚本且无编译错误。仍需在 Play Mode 中由用户完成真实文件上传和图片显示验收，因为这会调用配置的外部模型服务。

## 为什么不把 Python 自动翻译为 C#

本阶段目标是可靠展示 Matplotlib 结果。动态生成、编译并执行 C# 会扩大攻击面，且 Pandas/Matplotlib 语义无法稳定一对一迁移。Unity 只做上传、状态展示和资源显示，模型执行留在 Python 后端。

## 后续扩展

- 用结构化图表 JSON 代替任意绘图代码；
- Unity 原生交互图表和 IATK 等可视化工具；
- WebSocket 或 SSE 实时日志；
- 持久化数据库与任务队列；
- 任务取消、用户鉴权、容器沙箱和资源限额。
