# 从源码运行与构建

[返回 README](../README.md) · [项目简介与验证结果](project-profile.md)

## 环境与安装

以下步骤使用已验证的环境：Windows x64、Python 3.12、Node.js 24、pnpm 11 和 uv。准备这些工具后，从 PowerShell 克隆仓库并安装锁定的依赖：

```powershell
git clone https://github.com/HJH-0102/yantu-zhihang.git
Set-Location yantu-zhihang

$env:UV_PROJECT_ENVIRONMENT = (Join-Path $PWD '.venv')
uv sync --project apps/backend --locked --python 3.12 --extra import --extra test --extra build
pnpm --dir apps/desktop install --frozen-lockfile
```

## 启动

在仓库根目录执行：

```powershell
$env:YANTU_PYTHON = (Resolve-Path .venv/Scripts/python.exe).Path
pnpm --dir apps/desktop run dev
```

Electron 会启动本地业务服务。首次运行自动生成 SQLite 和示例学习数据，可先浏览「总览」「课程中心」和「代码实验室」，再按需要配置 AI 服务。

## 配置模型与可选能力

| 用途 | 配置方式 |
| --- | --- |
| AI 问答、辅导与生成 | 打开「设置 → 通用与 AI」，选择 DeepSeek 或讯飞星火，填写自己的接口地址、模型和 API 密钥。保存后可使用「测试当前连接」检查。 |
| 讯飞语音 | 使用对应语音功能时，按功能提示配置自己的讯飞服务凭据。 |
| 本地资料 | 在「资料中心」中导入自己的学习文档，等待解析和索引。 |
| 本地向量检索 | 准备 FastEmbed 兼容的 `BAAI/bge-small-zh-v1.5` 中文 ONNX 优化模型。将含 `model_optimized.onnx`、`tokenizer.json` 和相关配置的目录放入 `apps/backend/models/fast-bge-small-zh-v1.5/`，或启动前设置 `YANTU_EMBEDDING_MODEL_DIR` 指向该目录。未配置时仍可使用全文检索。 |
| C/C++ 实验 | 安装 MSYS2 UCRT64 MinGW-w64 GCC，将 `ucrt64/bin` 加入 `PATH`，或设置 `YANTU_TOOLCHAIN_DIR` 指向编译器目录。可在「设置 → 代码」中查看检测结果。代码实验室会在本机运行程序，请只运行自己编写或信任的代码。 |

模型调用按功能需要启用。不要把自己的 API 密钥写进源码或提交到版本库。

## 测试与打包

在仓库根目录运行后端测试、桌面端测试与生产构建：

```powershell
Push-Location apps/backend
try { & ../../.venv/Scripts/python.exe -m pytest -ra } finally { Pop-Location }
pnpm --dir apps/desktop test
pnpm --dir apps/desktop build
```

构建 Windows 可运行目录：

```powershell
powershell -ExecutionPolicy Bypass -File scripts/build.ps1
```

脚本构建本地后端和桌面端，并组装到 `apps/desktop/release/win-unpacked/`。在相同命令末尾加 `-Installer` 可生成安装器。构建产物保留在本地。

## 目录结构

```text
apps/
  backend/
    app/             FastAPI、模型接入、检索与业务服务
    migrations/      Alembic 数据迁移
    tests/           后端自动化测试
  desktop/
    electron/        主进程、预加载脚本与本地后端管理
    src/             Vue 页面和交互逻辑
    tests/           桌面端单元与组件测试
    e2e/             浏览器流程测试
    e2e-electron/    Electron 流程测试
docs/                使用说明与界面截图
scripts/             示例数据初始化及 Windows 构建脚本
```
