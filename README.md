# 研途智航

## 面向计算机考研 408 的智能伴学系统

[![YanTu CI](https://github.com/HJH-0102/yantu-zhihang/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/HJH-0102/yantu-zhihang/actions/workflows/ci.yml)
[![MIT 许可证](https://img.shields.io/badge/license-MIT-blue)](LICENSE)
[![Windows x64](https://img.shields.io/badge/platform-Windows%20x64-0078D4)](docs/deployment.md)

研途智航是一款 Windows 桌面应用，覆盖数据结构、计算机组成原理、操作系统和计算机网络。系统把课程资料、题库练习、错题复盘、AI 辅导与备考计划连接起来：一次作答留下的记录，可以用于定位薄弱点、安排后续练习，并在复习时回看。

项目背景：**第十五届“中国软件杯”大赛A3赛题项目**。学习流程、实现范围和验证记录见[项目简介与验证结果](docs/project-profile.md)。第一次使用可直接查看[从源码运行与构建](docs/deployment.md)。

![研途智航总览：展示示例学习状态、任务与考研进度](docs/images/dashboard.jpg)

上图为公开源码构建后的总览首页，界面使用示例数据。

## 功能

- **课程学习与资料检索**：按 408 四门课程组织章节和知识点，提供课程工作台、知识图谱和知识卡片；可导入本地资料、建立索引并回查问答引用。
- **题库训练与错题复盘**：支持题库练习和模拟考试。作答结果可进入错题与学习记录，供复盘和后续任务安排参考。
- **研途助手与跨窗口搜题**：支持直接问答和分步辅导，可从桌面悬浮入口框选题目；在回答引用本地资料时，可查看来源。
- **备考计划与数字分身**：查看学习任务、进度及学习画像。用户确认后，建议可纳入备考计划；画像可回看相关学习证据。
- **资源工坊与计算机实践**：可按知识点生成交互课件、思维导图、学习音频和分层练习；可在代码实验室运行代码、查看评审，并通过 408 模拟器观察算法过程。
- **择校与复试**：支持查看院校和专业信息、对比备选院校，以及进行复试模拟。

## 技术实现

| 层次 | 实现 |
| --- | --- |
| 桌面端 | Electron、Vue 3、TypeScript、Vite、Pinia |
| 本地服务与数据 | FastAPI、Uvicorn、SQLAlchemy、Alembic、SQLite |
| 资料解析与检索 | 文档解析与分块、SQLite FTS5 中文全文检索、可选 FastEmbed 中文向量检索 |
| AI 辅导与学习流程 | DeepSeek / 讯飞星火可配置接入；规则路由、Pydantic 结构化结果、运行记录与状态写回 |
| 构建与验证 | uv、pnpm、PyInstaller、electron-builder、pytest、Vitest |

目录结构、服务配置、开发测试和 Windows 打包步骤见[从源码运行与构建](docs/deployment.md)。

## 源码与验证

仓库包含桌面端、本地后端、数据库迁移、依赖锁定文件、构建脚本和自动化测试。首次启动会初始化示例数据；公开副本不含个人学习数据库、服务密钥、模型权重或 C/C++ 工具链。

首次公开发布的验证中，后端 **103 项通过、3 项跳过**，桌面端 **17 个文件、36 项通过**。Windows 可运行目录构建成功，使用新配置启动后，本地服务、SQLite 和 408 四门课程均可用。测试范围和跳过原因见[项目简介与验证结果](docs/project-profile.md)。

## 许可与素材

研途智航自有代码采用 [MIT 许可证](LICENSE)。第三方依赖和素材沿用各自的许可与署名要求。院校图标的来源见[图标来源文件](apps/desktop/src/data/schoolLogoSources.json)。
