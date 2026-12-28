# 研途智航——计算机考研智能伴学系统

## 第十五届“中国软件杯”大赛A3赛题项目

研途智航是一款面向计算机考研 408 的桌面伴学工具。它把课程资料、题库练习、错题、AI 辅导和备考计划连接起来，让作答与复盘记录可以用于安排下一步学习。代码实验室和算法模拟用于查看程序运行结果和算法过程。

桌面端使用 Electron、Vue 和 Vite；本地服务使用 FastAPI、SQLAlchemy 和 SQLite。首次启动自动初始化示例数据。

## 从源码运行

环境：Windows x64、Python 3.12、Node.js 24、pnpm 11、uv。在仓库根目录打开 PowerShell：

```powershell
$env:UV_PROJECT_ENVIRONMENT = (Join-Path $PWD '.venv')
uv sync --project apps/backend --locked --python 3.12 --extra import --extra test --extra build
pnpm --dir apps/desktop install --frozen-lockfile
$env:YANTU_PYTHON = (Resolve-Path .venv/Scripts/python.exe).Path
pnpm --dir apps/desktop run dev
```

Electron 会启动本地后端。模型服务可在「设置 → 通用与 AI」中选择 DeepSeek 或讯飞星火并填写自己的密钥。语音功能如使用讯飞，按对应功能填写自己的服务凭据。仓库不包含任何预置服务账号或密钥。

## 测试与构建

```powershell
Push-Location apps/backend
try { & ../../.venv/Scripts/python.exe -m pytest -ra } finally { Pop-Location }
pnpm --dir apps/desktop test
pnpm --dir apps/desktop build
powershell -ExecutionPolicy Bypass -File scripts/build.ps1
```

最后一条命令生成 Windows 可运行目录 `apps/desktop/release/win-unpacked/`；加 `-Installer` 可生成安装器。公开仓库仅提供源码，构建产物在本地生成。依赖本地编译器或未随源码分发的题库、教材的测试，在对应资源缺失时会跳过。

## 可选配置

- **本地向量检索**：准备 FastEmbed 兼容的 `BAAI/bge-small-zh-v1.5` 中文 ONNX 模型（Qdrant 发布的优化版），将含 `model_optimized.onnx`、`tokenizer.json` 和相关配置文件的目录放在 `apps/backend/models/fast-bge-small-zh-v1.5/`，或启动前设置 `YANTU_EMBEDDING_MODEL_DIR`。未配置时仍可使用全文检索。
- **C/C++ 运行**：安装 MSYS2 UCRT64 MinGW-w64 GCC，将 `ucrt64/bin` 加入 `PATH`，或设置 `YANTU_TOOLCHAIN_DIR` 指向该目录。Python 运行使用应用配置的解释器。仅运行自己编写或信任的代码。
- **学习资料**：可在资料中心导入自己的文档。公开副本以源码生成的示例题启动，不附带比赛真题汇总、第三方教材快照或个人学习数据。
