# mcp_tools.py
from fastmcp import FastMCP
import json
import re
import os
from openai import OpenAI

# ================= 模型参数配置 =================
MY_BASE_URL = "https://api.deepseek.com/v1"
MY_API_KEY = "你的API_KEY"
MY_MODEL_NAME = "deepseek-flash"
# ================================================

mcp = FastMCP("nongzhengce-tools")
client = OpenAI(base_url=MY_BASE_URL, api_key=MY_API_KEY)

TRIPLES_FILE = "triples.json"

# ==========================================
# 工具 1：多文档冲突检测
# ==========================================
@mcp.tool
def check_conflict(text_a: str, source_a: str, text_b: str, source_b: str) -> dict:
    """判断两条政策条款是否存在条件、数值或范围上的冲突"""
    prompt = f"""判断以下两条条款是否存在事实冲突或条件矛盾。
只输出 JSON，不要输出任何其他解释，格式如下：
{{"has_conflict": true/false, "conflict_point": "冲突描述或空", "resolution_hint": "化解线索或空"}}
来源A（{source_a}）：{text_a}
来源B（{source_b}）：{text_b}"""
    try:
        resp = client.chat.completions.create(
            model=MY_MODEL_NAME,
            messages=[{"role": "user", "content": prompt}],
            temperature=0
        )
        raw_content = resp.choices[0].message.content
        start = raw_content.find("{")
        end = raw_content.rfind("}") + 1
        if start != -1 and end != -1:
            return json.loads(raw_content[start:end])
        return {"has_conflict": False, "conflict_point": "无法解析模型返回", "resolution_hint": ""}
    except Exception as e:
        return {"has_conflict": False, "conflict_point": f"调用异常: {e}", "resolution_hint": ""}

# ==========================================
# 工具 2：本体半自动抽取与动态更新
# ==========================================
@mcp.tool
def extract_ontology(text: str) -> dict:
    """从新政策文本中抽取实体关系三元组，并动态增量更新到本体文件 triples.json"""
    prompt = """你是一个农业政策知识图谱专家。请从以下文本中抽取实体关系三元组。
关系类型限定为：["适用主体", "补贴标准", "适用条件", "主管部门", "例外情形"]。
严格输出 JSON 数组格式，不要输出任何其他解释，格式如下：
[{"head": "实体1", "relation": "关系类型", "tail": "实体2"}]

需要抽取的文本如下：
""" + text

    try:
        resp = client.chat.completions.create(
            model=MY_MODEL_NAME,
            messages=[{"role": "user", "content": prompt}],
            temperature=0
        )
        content = resp.choices[0].message.content
        json_match = re.search(r'\[.*\]', content, re.S)
        parsed_data = json.loads(json_match.group()) if json_match else []

        new_triples = []
        for item in parsed_data:
            if isinstance(item, dict):
                h = item.get("head") or item.get("主体")
                r = item.get("relation") or item.get("关系")
                t = item.get("tail") or item.get("客体")
                if h and r and t:
                    new_triples.append({"head": h, "relation": r, "tail": t})

        # 读取旧本体并去重追加
        existing = []
        if os.path.exists(TRIPLES_FILE):
            try:
                with open(TRIPLES_FILE, "r", encoding="utf-8") as f:
                    existing = json.load(f)
            except Exception:
                existing = []

        seen = {(t["head"], t["relation"], t["tail"]) for t in existing if isinstance(t, dict) and "head" in t}
        added = 0
        for t in new_triples:
            key = (t["head"], t["relation"], t["tail"])
            if key not in seen:
                existing.append(t)
                seen.add(key)
                added += 1

        with open(TRIPLES_FILE, "w", encoding="utf-8") as f:
            json.dump(existing, f, ensure_ascii=False, indent=2)

        return {
            "status": "success",
            "added_count": added,
            "total_count": len(existing),
            "new_triples": new_triples
        }
    except Exception as e:
        return {"status": "error", "message": str(e)}

# ==========================================
# 启动服务
# ==========================================
if __name__ == "__main__":
    print("MCP 服务正在启动...")
    print("端点: http://0.0.0.0:8000/mcp")
    mcp.run(transport="http", host="0.0.0.0", port=8000)