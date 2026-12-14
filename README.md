# Nexent-Policy-Agent

华为 ModelEngine Nexent 赛题三参赛作品：基于华为 ModelEngine Nexent 打造可进化决策智能体。

应用场景：涉农政策合规核验与跨文档冲突检测。

## 项目简介

本项目面向涉农政策核验场景，基于华为 ModelEngine Nexent 平台构建可进化决策智能体。系统以 Nexent 原生知识库 RAG 能力为底座，通过自定义 MCP 协议工具补齐平台缺少的推理与结构化能力，实现四类核心功能：

- 单文档精准检索与决策链路溯源
- 跨文档条款冲突检测与结构化对照
- 低资源场景下知识图谱本体半自动抽取与动态增量更新
- Skill 编排与 “检索 — 推理 — 反馈” 双驱动执行流

## 核心能力与赛题对应

表格

| 赛题要求 | 本项目实现 |
| --- | --- |
| 多模态、多文档数据资产统一认知 | 构建 107 份涉农政策文档知识库，使用 `BAAI/bge-m3` 向量化，共 1116 个分块 |
| 低资源场景本体半自动构建与动态更新 | MCP 工具 `extract_ontology` 自动抽取三元组，并增量写入 `triples.json` |
| 深度集成 MCP 协议与 Skills 编排 | MCP 服务 `nongzhengce-tools` 提供 `check_conflict`、`extract_ontology`；Skill `compliance-checker` 负责编排调用 |
| 跨文档多跳推理、决策链路可溯源 | 结论逐条标注来源文件名；检索不足时明确拒答，不编造依据 |
| 可离线运行、开源友好 | 仅依赖 `fastmcp`、`openai`，代码完整开源，采用 MIT 协议 |

## 仓库目录说明

- `SKILL.md`：Nexent Skill 编排配置（`compliance-checker`）
- `mcp_tools.py`：FastMCP 服务源码，包含 `check_conflict`、`extract_ontology` 两个 MCP 工具
- `triples.json`：本体三元组增量数据（当前累计 12 条）
- `requirements.txt`：Python 依赖清单
- `screenshots/`：核心运行证据截图
- `.gitignore`、`LICENSE`：Git 忽略配置与 MIT 开源协议

## 快速复现路径

### 环境要求

- Docker 与 Docker Compose
- Python 3.10 及以上（`fastmcp` 依赖）
- 可访问的大模型与向量模型服务（用于 Nexent 模型接入）

### 第一步：部署 Nexent 平台

执行：

```
git clone https://github.com/ModelEngine-Group/nexent.git
cd nexent
bash deploy.sh docker --defaults
```

启动完成后，在浏览器访问 [http://localhost:3000](http://localhost:3000) 完成初始化。

> 
> Windows 用户需在 WSL 或 Git Bash 中执行上述命令，PowerShell 下 `bash` 不可用。

### 第二步：模型接入

在左侧导航「模型配置」中接入：

- 大语言模型：如 `deepseek-chat`、`deepseek-flash`
- 向量模型：`BAAI/bge-m3`

### 第三步：接入 MCP 服务

1. 安装依赖：

```
pip install -r requirements.txt
```

2. 修改 `mcp_tools.py` 中的 `MY_BASE_URL`、`MY_API_KEY`、`MY_MODEL_NAME`，填入本机可用配置。
3. 启动 MCP 服务：

```
python mcp_tools.py
```

出现 `端点: http://0.0.0.0:8000/mcp` 即表示启动成功。

4. 在 Nexent「MCP 仓库 → 我的 MCP」中添加远程链接：

- 服务器名称：`nongzhengce`
- 服务器 URL：`http://host.docker.internal:8000/mcp`
- 协议：`streamable-http`

保存后执行连通性校验并启用，确认识别出 2 个工具。

### 第四步：上传 Skill 并配置智能体

1. 在「Skill 仓库」上传 `SKILL.md`。
2. 创建智能体，名称设为「涉农政策核验智能体」。
3. 挂载能力：

- 知识库：涉农政策知识库
- 技能：`compliance-checker`
- 工具：`check_conflict`、`extract_ontology`

4. 在角色设定中写入 “结论必须标注来源、严禁编造” 等约束，保存并上线。

## 演示验证要点

1. **单文档精准溯源**：询问 “山东 2026 年耕地地力保护补贴的对象和标准”，输出带「来源：地方 01_山东 2026 年耕地地力保护补贴通知.pdf」的结论；文档未给出具体金额时，明确回答 “未找到明确依据”。
2. **跨文档冲突检测**：比对地方 01 与补贴 11，读取 `compliance-checker` 技能并调用 `check_conflict`，输出条款对照表、来源引用、`has_conflict: false` 的判定结果，以及两者的适用情形差异提示。
3. **本体动态更新**：输入《安徽省 2026 年农机购置补贴新规》，调用 `extract_ontology`，返回 “本次新增 3 条，当前总计 12 条”。

## 开源协议

本项目采用 [MIT License](LICENSE) 开源。
