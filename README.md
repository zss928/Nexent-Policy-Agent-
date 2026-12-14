# 涉农政策核验智能体（Nexent Policy Agent）

> 第十一届华为 ICT 大赛创新赛 · 赛题 3「基于华为 ModelEngine Nexent 打造可进化决策智能体」
> 参赛队伍：南京邮电大学 · 智邮征程队

面向基层工作人员与农户的涉农政策核验智能体。在华为 ModelEngine Nexent 平台上，
把**政策原文检索**与**政策本体（知识图谱）**两路证据合并推理，输出可溯源的合规结论，
并支持从新政策文本中半自动抽取三元组、增量写入本体，使知识入库后**下一轮问答立即生效**。

---

## 一、解决什么问题

涉农补贴、农业保险类政策文件多、发文跨度大、地域差异强，新旧文件并存且部分条款相互冲突。
基层核验时存在三个具体困难：

| 痛点 | 具体表现 | 本项目的做法 |
|---|---|---|
| 跨文档推理难 | 一次申报要同时满足 3～5 份文件的条件，人工逐份比对易漏关键条款 | 多文档检索 + 本体五槽位对齐 |
| 条款冲突难发现 | 地方文件与省级文件在补贴对象、承担比例上互相矛盾，靠人眼比对不可靠 | `check_conflict` 工具按维度逐项判定 |
| 知识更新滞后 | 新政策发布后知识库要重建，结构化知识无法积累 | `extract_ontology` 抽取三元组增量入库，闭环回流 |

---

## 二、整体架构

```
                     ┌─────────────────────────────┐
   用户提问 ────────► │  Nexent 智能体(带 Skill 编排) │
                     └──────────────┬──────────────┘
                                    │
              ┌─────────────────────┴─────────────────────┐
              ▼                                           ▼
   lookup_ontology（本体召回）              knowledge_base_search（原文检索）
   triples.json · 5 类关系                  107 份政策 / 1116 分块
              │                                           │
              └─────────────────────┬─────────────────────┘
                                    ▼
                        合并推理（以原文为准，本体对齐槽位）
                                    │
              ┌─────────────────────┴─────────────────────┐
              ▼                                           ▼
   check_conflict（跨文档冲突判定）           结论输出（标注来源文件名）
              │
              ▼
   extract_ontology（新政策入库）──► triples.json ──► 下一轮 lookup 立即生效
```

关键设计：**本体不是只写不读的存档**。`extract_ontology` 写入的三元组，会在下一轮问答中
被 `lookup_ontology` 读回并拼入推理上下文，形成「召回—检索—推理—判定—更新—再召回」的闭环。

---

## 三、目录结构

```
.
├── mcp_tools.py        # MCP 服务源码（FastMCP，4 个工具 + 本体读写）
├── SKILL.md            # Nexent Skill 配置（触发条件、allowed-tools、执行规范）
├── triples.json        # 政策本体数据（当前 12 条三元组）
├── requirements.txt    # 依赖清单（版本区间锁定）
├── screenshots/        # 演示截图（知识库、MCP 连通、冲突检测、本体更新）
├── LICENSE
└── README.md
```

---

## 四、快速开始

### 1. 环境要求

- Python 3.10 及以上（`fastmcp` 依赖）
- 可访问的 OpenAI 兼容大模型服务（默认 DeepSeek）
- 接入 Nexent 时另需 Docker 与 Docker Compose

### 2. 安装依赖

```bash
pip install -r requirements.txt
```

### 3. 配置环境变量

```bash
export MY_BASE_URL="https://api.deepseek.com/v1"
export MY_API_KEY="你的模型服务密钥"
export MY_MODEL_NAME="deepseek-flash"
# 可选：自定义本体文件位置，默认为脚本同目录下的 triples.json
export TRIPLES_FILE="/path/to/triples.json"
```

> 密钥只通过环境变量注入，不要写进源码。`mcp_tools.py` 中读取方式为
> `os.getenv("MY_API_KEY", "")`——请确认传入的是**变量名**而不是密钥本身，
> 否则会取到空串，所有模型调用返回 401。

### 4. 启动 MCP 服务

```bash
python mcp_tools.py
```

启动后输出：

```
MCP 服务正在启动...
本体文件: /path/to/triples.json
端点: http://0.0.0.0:8000/mcp
```

传输方式 `http`（streamable-http），监听 `0.0.0.0:8000`。

---

## 五、MCP 工具清单

| 工具 | 用途 | 入参 | 主要返回字段 |
|---|---|---|---|
| `lookup_ontology` | 按用户问题从本体库召回 Top-K 三元组，返回可直接拼入上下文的片段 | `query`、`top_k`（默认 8） | `matched_count` `total_count` `matches` `context` |
| `check_conflict` | 判定两份政策条款是否存在事实冲突或条件矛盾 | `text_a` `source_a` `text_b` `source_b` | `status` `has_conflict` `conflict_point` `resolution_hint` |
| `extract_ontology` | 从新政策文本抽取三元组，去重后增量写入本体 | `text`、`source_doc` | `status` `added_count` `total_count` `new_triples` `rejected_count` |
| `ontology_stats` | 汇报本体规模，按关系类型与来源文档分布 | — | `total_count` `by_relation` `by_source` |

### 召回打分规则

`lookup_ontology` 全程**不调用大模型**，打分是确定性的，同一问题重复提问结果一致：

| 计分项 | 权重 |
|---|---|
| 头实体整串命中 | +3.0 |
| 尾实体整串命中 | +1.5 |
| 头实体字符覆盖率 | ×2.5 |
| 尾实体字符覆盖率 | ×2.0 |

字符覆盖率低于 0.5 的项不计分；总分 ≥ 0.9 判为命中，按得分降序取 `top_k`。

### 失败语义（重要）

`check_conflict` 在模型调用异常或返回无法解析时，返回：

```json
{
  "status": "error",
  "has_conflict": null,
  "note": "本次未得出判定，请转人工复核，不得视为无冲突。"
}
```

**系统故障不等于「无冲突」**。下游 Skill 与提示词必须据此写明「本次未能判定」，
严禁表述为「经检测无冲突」，避免把技术异常变成合规结论。

---

## 六、本体数据格式

`triples.json` 为 JSON 数组，单条三元组：

```json
{
  "head": "耕地地力保护补贴",
  "relation": "适用主体",
  "tail": "拥有耕地承包权的种地农民"
}
```

- `relation` 限定为五类：`适用主体`、`补贴标准`、`适用条件`、`主管部门`、`例外情形`。
  超出白名单的关系由 `extract_ontology` 直接拒收，并计入 `rejected_count`。
- `source`（可选）：来源文档名，由 `extract_ontology` 写入新条目时自动附加。
  当前存量 12 条为早期人工整理，未带该字段，因此召回时来源显示为「未标注来源」。

当前规模：**12 条**（主管部门 4、补贴标准 3、适用主体 2、例外情形 2、适用条件 1）。

---

## 七、接入 Nexent

1. **部署平台**

   ```bash
   git clone https://github.com/ModelEngine-Group/nexent
   cd nexent && bash deploy.sh docker --defaults
   ```

   完成后访问 `http://localhost:3000` 初始化，并在「模型配置」接入大语言模型
   （deepseek 系列）与向量模型 `BAAI/bge-m3`。

2. **接入 MCP 服务**

   在「MCP 仓库 → 我的 MCP」添加远程链接：

   | 字段 | 值 |
   |---|---|
   | 服务器名称 | `nongzhengce` |
   | URL | `http://host.docker.internal:8000/mcp` |
   | 协议 | `streamable-http` |

   连通性校验通过后应识别出 **4 个工具**。

3. **上传 Skill**

   在「Skill 仓库」上传 `SKILL.md`（技能名 `compliance-checker`，已声明四个 allowed-tools）。

4. **配置智能体**

   挂载涉农政策知识库（107 份文档 / 1116 分块）、`compliance-checker` 技能及 4 个 MCP 工具；
   在角色设定中写入来源标注、禁止编造、检索不足即拒答、每次回答前先调用 `lookup_ontology`
   等约束，保存并上线。

---

## 八、验证

无需独立测试脚本，直接对工具发起调用即可自查：

```bash
python mcp_tools.py          # 终端 1：启动服务
# 终端 2：用任意 MCP 客户端连接 http://127.0.0.1:8000/mcp，依次调用四个工具
```

预期结果：

| 操作 | 预期 |
|---|---|
| `ontology_stats()` | `total_count = 12`，`relations_allowed` 为五类 |
| `lookup_ontology("安徽省农机购置补贴单台最高补多少")` | `matched_count = 3` |
| `lookup_ontology("耕地地力保护补贴的对象是谁")` | `matched_count = 4` |
| `check_conflict` 传入两条地方/省级条款 | `status = ok`，`has_conflict` 与 `conflict_point` 须与条款实际内容一致；模型不可用时为 `status = error`、`has_conflict = null` |
| 输入含新政策文本的 `extract_ontology` | `added_count > 0`，`total_count` 递增 |

### 演示案例

1. **单文档精准检索与溯源**：问「山东 2026 年耕地地力保护补贴的对象和标准」，
   结论逐条标注来源文件名，检索不到时明确回答「未找到明确依据」。
2. **跨文档冲突检测**：输入「地方 01 与补贴 11 在补贴对象／承担比例上是否冲突」，
   输出冲突点与各自出处对照。
3. **本体增量更新**：导入《安徽省 2026 年农机购置补贴新规》，新增 3 条三元组，
   总计 12 条；随后用「安徽省农机购置补贴单台最高补多少」提问，
   `lookup_ontology` 即时命中新增条目——证明写入即被消费。

---

## 九、设计取舍与限制

- **为什么本体召回不用向量检索**：12 条结构化事实用确定性字面打分即可，快、可复现、
  不消耗 token，现场演示不受网络波动影响；规模上到千条后再考虑换向量召回。
- **为什么工具少而集中**：四工具覆盖检索、判定、写入、统计四类动作，
  与 Skill 的 allowed-tools 一一对应，降低编排歧义。
- **当前局限**：
  - 本体规模 12 条，尚未覆盖全部 107 份文档；
  - 五类关系对「申报流程」「办理时限」等程序性条款刻画能力有限；
  - 存量条目缺 `source` 字段，溯源依赖原文检索兜底。
- **后续计划**：扩展关系类型、增加批量抽取与人工校核环节、统计召回命中率与冲突识别准确率。

---

## 十、许可

见 [LICENSE](LICENSE)。
