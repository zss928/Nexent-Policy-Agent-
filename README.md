# Nexent-Policy-Agent

华为 ModelEngine Nexent 赛题3：基于华为 ModelEngine Nexent 打造可进化决策智能体  
应用场景：涉农政策合规核验与跨文档冲突检测

## 项目简介

本项目面向涉农政策核验场景，基于华为 ModelEngine Nexent 平台构建可进化决策智能体。系统结合 Nexent 原生知识库 RAG 能力与自定义 MCP 协议工具，实现：

- 单文档精准检索与决策链路溯源
- 跨文档条款冲突检测与结构化对照
- 低资源场景下知识图谱本体半自动抽取与动态增量更新
- Skill 编排与“检索—推理—反馈”双驱动执行流

## 核心能力与赛题对应

| 赛题要求 | 本项目实现 |
|---|---|
| 多模态/多文档数据资产统一认知 | 构建 107 份涉农政策文档知识库，使用 `BAAI/bge-m3` 向量化，共 1116 个分块 |
| 低资源场景本体半自动构建与动态更新 | MCP 工具 `extract_ontology` 自动抽取三元组并增量写入 `triples.json` |
| 深度集成 MCP 协议与 Skills 编排 | MCP 服务 `nongzhengce-tools` 提供 `check_conflict`、`extract_ontology`；Skill `compliance-checker` 负责编排 |
| 跨文档多跳推理、决策链路可溯源 | 结论逐条标注（来源：文件名），检索不足时明确拒答，不编造 |
| 可离线运行 / 开源友好 | 仅依赖 `fastmcp`、`openai`，完整开源，MIT 协议 |

## 仓库目录说明

- `SKILL.md`：Nexent Skill 编排配置（`compliance-checker`）
- `mcp_tools.py`：FastMCP 服务源码，包含 `check_conflict`、`extract_ontology` 两个 MCP 工具
- `triples.json`：本体三元组增量数据（演示累计 12 条）
- `requirements.txt`：Python 依赖清单
- `screenshots/`：核心运行证据截图
- `.gitignore` / `LICENSE`：Git 忽略配置与 MIT 开源协议

## 快速复现路径

### 第一步：部署 Nexent 平台

确保本机已安装 Docker，执行：
git clone https://github.com/ModelEngine-Group/nexent.git
cd nexent
bash deploy.sh docker --defaults
启动后浏览器访问 http://localhost:3000 完成初始化。

### 第二步：模型接入

在左侧导航「模型配置」中接入：
- 大语言模型：如 deepseek-chat / deepseek-flash
- 向量模型：BAAI/bge-m3

### 第三步：MCP 接入步骤

1. 安装依赖：
pip install -r requirements.txt

2. 修改 mcp_tools.py 中的 MY_BASE_URL、MY_API_KEY、MY_MODEL_NAME 为本机可用配置。

3. 启动 MCP 服务：
python mcp_tools.py
看到 端点: http://0.0.0.0:8000/mcp 即启动成功。

4. 在 Nexent「MCP 仓库 → 我的 MCP」添加远程链接：
- 服务器名称：nongzhengce
- 服务器 URL：http://host.docker.internal:8000/mcp
- 协议：streamable-http
- 连通性校验并启用，确认识别出 2 个工具

### 第四步：Skill 上传与智能体配置

1. 在「Skill 仓库」上传 SKILL.md。
2. 创建智能体，名称：涉农政策核验智能体。
3. 挂载：
- 知识库：涉农政策知识库
- 技能：compliance-checker
- 工具：check_conflict、extract_ontology
4. 角色设定中写入“结论必须标注来源、严禁编造”等约束，保存并上线。

## 演示验证要点

1. 单文档精准溯源：询问“山东2026年耕地地力保护补贴对象和标准”，输出带（来源：地方01_山东2026年耕地地力保护补贴通知.pdf），无具体金额时明确回答“未找到明确依据”。
2. 跨文档冲突检测：比对 地方01 与 补贴11，读取 compliance-checker 技能并调用 check_conflict，输出对照表、来源引用与 has_conflict: false 及适用差异提示。
3. 本体动态更新：输入《安徽省2026年农机购置补贴新规》，调用 extract_ontology，返回“本次新增 3 条，当前总计 12 条”。

## 开源协议

MIT License
