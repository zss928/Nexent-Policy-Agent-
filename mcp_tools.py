# mcp_tools.py  —— 涉农政策核验智能体 MCP 服务

from __future__ import annotations

import json
import os
import re
import threading
from datetime import datetime, timezone
from typing import Any, Dict, List

from fastmcp import FastMCP
from openai import OpenAI

# ================= 模型参数（环境变量注入，不再硬编码） =================
MY_BASE_URL = os.getenv("MY_BASE_URL", "https://api.deepseek.com/v1")
MY_API_KEY = os.getenv("MY_API_KEY", "")
MY_MODEL_NAME = os.getenv("MY_MODEL_NAME", "deepseek-flash")
TRIPLES_FILE = os.getenv(
    "TRIPLES_FILE",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "triples.json"),
)

# 本体槽位白名单：模型输出超出这 5 类一律拒收，避免本体被污染
RELATIONS = ("适用主体", "补贴标准", "适用条件", "主管部门", "例外情形")

mcp = FastMCP("nongzhengce-tools")
client = OpenAI(base_url=MY_BASE_URL, api_key=MY_API_KEY or "EMPTY")

_LOCK = threading.Lock()


# ============================ 内部工具函数 ============================
def _call_llm(prompt: str) -> str:
    """单次模型调用；抽成独立函数，便于离线测试替换。"""
    resp = client.chat.completions.create(
        model=MY_MODEL_NAME,
        messages=[{"role": "user", "content": prompt}],
        temperature=0,
    )
    return resp.choices[0].message.content or ""


def _load_triples() -> List[Dict[str, Any]]:
    if not os.path.exists(TRIPLES_FILE):
        return []
    try:
        with open(TRIPLES_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        return [t for t in data if isinstance(t, dict) and "head" in t]
    except (json.JSONDecodeError, OSError):
        # 文件损坏时不要静默清空，交给调用方决定
        raise


def _save_triples(items: List[Dict[str, Any]]) -> None:
    """加锁 + 临时文件原子替换，避免并发写与半写坏文件。"""
    with _LOCK:
        tmp = f"{TRIPLES_FILE}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(items, f, ensure_ascii=False, indent=2)
        os.replace(tmp, TRIPLES_FILE)


def _extract_json_blocks(raw: str) -> List[Any]:
    """从模型返回里稳健地挖出 JSON：整体解析 → 逐个 raw_decode 扫描，不再用贪婪正则。"""
    raw = (raw or "").strip()
    if not raw:
        return []
    try:
        return [json.loads(raw)]
    except json.JSONDecodeError:
        pass

    decoder = json.JSONDecoder()
    found: List[Any] = []
    for m in re.finditer(r"[\[{]", raw):
        try:
            obj, _ = decoder.raw_decode(raw[m.start():])
            found.append(obj)
        except json.JSONDecodeError:
            continue
    return found


def _norm(s: str) -> str:
    return re.sub(r"[\s，。、；：（）()《》\"'·,.;:!?？]", "", str(s or ""))


def _char_cov(needle: str, hay: str) -> float:
    """needle 的去重字符有多少比例出现在 hay 中，用于处理"土地已流转"↔"土地流转"这类换序表达。"""
    n = set(_norm(needle))
    if not n:
        return 0.0
    return len(n & set(hay)) / len(n)


def _score_triple(query: str, triple: Dict[str, Any]) -> float:
    """确定性匹配打分，便于复现与解释（不依赖模型，演示不会飘）。"""
    q = _norm(query)
    head = _norm(triple.get("head", ""))
    tail = _norm(triple.get("tail", ""))
    score = 0.0
    if head and head in q:
        score += 3.0
    if tail and tail in q:
        score += 1.5
    hc = _char_cov(head, q)
    tc = _char_cov(tail, q)
    if hc >= 0.5:  # 覆盖率过低的不计入，避免"农户"这种泛词把整库都拉进来
        score += 2.5 * hc
    if tc >= 0.5:
        score += 2.0 * tc
    return score


# ============================ 工具 1：本体召回（闭环关键） ============================
def _lookup_ontology(query: str, top_k: int = 8) -> Dict[str, Any]:
    try:
        triples = _load_triples()
    except Exception as e:  # noqa: BLE001
        return {"status": "error", "error": f"本体文件读取失败: {e}", "context": ""}

    scored = [(_score_triple(query, t), t) for t in triples]
    hits = sorted([x for x in scored if x[0] >= 0.9], key=lambda x: -x[0])[: max(1, top_k)]

    if not hits:
        return {
            "status": "ok",
            "matched_count": 0,
            "total_count": len(triples),
            "matches": [],
            "context": "【本体增强】知识图谱中未匹配到相关三元组。请仅依据知识库检索结果作答；若无依据，直接回答「未找到明确依据」，不得推测。",
        }

    lines = ["【本体增强·来自知识图谱】以下结构化事实已通过本体核验，可作为推理约束："]
    for i, (_, t) in enumerate(hits, 1):
        src = t.get("source") or "未标注来源"
        lines.append(f"{i}. {t['head']} —[{t.get('relation', '')}]→ {t['tail']}（来源：{src}）")
    lines.append("若本体与检索原文冲突，以原文为准，并在结论中标注该冲突。")

    return {
        "status": "ok",
        "matched_count": len(hits),
        "total_count": len(triples),
        "matches": [t for _, t in hits],
        "context": "\n".join(lines),
    }


@mcp.tool
def lookup_ontology(query: str, top_k: int = 8) -> dict:
    """【推理前必调】按用户问题从知识图谱(triples.json)召回相关三元组，返回可直接拼入推理上下文的本体增强片段。每轮检索后调用，使新抽取的本体即时作用于决策。"""
    return _lookup_ontology(query, top_k)


# ============================ 工具 2：冲突检测 ============================
def _check_conflict(text_a: str, source_a: str, text_b: str, source_b: str) -> Dict[str, Any]:
    prompt = f"""判断以下两条政策条款是否存在事实冲突或条件矛盾。
只输出 JSON，不要输出任何其他解释，格式如下：
{{"has_conflict": true/false, "conflict_point": "冲突描述或空", "resolution_hint": "化解线索或空"}}
来源A（{source_a}）：{text_a}
来源B（{source_b}）：{text_b}"""
    try:
        raw = _call_llm(prompt)
    except Exception as e:  # noqa: BLE001
        # 关键纠错：调用失败绝不冒充"无冲突"
        return {
            "status": "error",
            "has_conflict": None,
            "conflict_point": "",
            "resolution_hint": "",
            "error": f"模型调用异常: {e}",
            "note": "本次未得出判定，请转人工复核，不得视为无冲突。",
        }

    blocks = _extract_json_blocks(raw)
    for b in blocks:
        if isinstance(b, dict) and "has_conflict" in b:
            val = b.get("has_conflict")
            if isinstance(val, str):
                val = val.strip().lower() in ("true", "是", "1", "yes")
            return {
                "status": "ok",
                "has_conflict": bool(val),
                "conflict_point": b.get("conflict_point", "") or "",
                "resolution_hint": b.get("resolution_hint", "") or "",
            }

    return {
        "status": "error",
        "has_conflict": None,
        "conflict_point": "",
        "resolution_hint": "",
        "error": "模型返回无法解析为约定 JSON",
        "raw": (raw or "")[:300],
        "note": "本次未得出判定，请转人工复核，不得视为无冲突。",
    }


@mcp.tool
def check_conflict(text_a: str, source_a: str, text_b: str, source_b: str) -> dict:
    """判断两条政策条款是否存在条件、数值或范围上的冲突。返回 status=ok 时 has_conflict 为布尔值；status=error 时 has_conflict 为 null，表示"未判定"，必须转人工复核，不得当作无冲突。"""
    return _check_conflict(text_a, source_a, text_b, source_b)


# ============================ 工具 3：本体抽取与增量更新 ============================
def _extract_ontology(text: str, source_doc: str = "未命名政策文本") -> Dict[str, Any]:
    prompt = """你是一个农业政策知识图谱专家。请从以下文本中抽取实体关系三元组。
关系类型限定为：["适用主体", "补贴标准", "适用条件", "主管部门", "例外情形"]。
严格输出 JSON 数组格式，不要输出任何其他解释，格式如下：
[{"head": "实体1", "relation": "关系类型", "tail": "实体2"}]

需要抽取的文本如下：
""" + text
    try:
        raw = _call_llm(prompt)
    except Exception as e:  # noqa: BLE001
        return {"status": "error", "message": f"模型调用异常: {e}"}

    parsed: List[Any] = []
    for block in _extract_json_blocks(raw):
        if isinstance(block, list):
            parsed.extend(block)
        elif isinstance(block, dict):
            parsed.append(block)

    new_triples: List[Dict[str, str]] = []
    rejected: List[Dict[str, Any]] = []
    for item in parsed:
        if not isinstance(item, dict):
            continue
        h = _norm(item.get("head") or item.get("主体") or "")
        r = (item.get("relation") or item.get("关系") or "").strip()
        t = _norm(item.get("tail") or item.get("客体") or "")
        if not (h and r and t):
            rejected.append({"item": item, "reason": "字段缺失"})
        elif r not in RELATIONS:
            rejected.append({"item": item, "reason": f"关系类型不在白名单: {r}"})
        else:
            new_triples.append(
                {
                    "head": h,
                    "relation": r,
                    "tail": t,
                    "source": source_doc,
                    "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                }
            )

    try:
        existing = _load_triples()
    except Exception as e:  # noqa: BLE001
        return {"status": "error", "message": f"本体文件损坏，已中止写入以保护原数据: {e}"}

    seen = {(_norm(t.get("head", "")), t.get("relation", ""), _norm(t.get("tail", ""))) for t in existing}
    added = 0
    for t in new_triples:
        key = (t["head"], t["relation"], t["tail"])
        if key not in seen:
            existing.append(t)
            seen.add(key)
            added += 1

    try:
        _save_triples(existing)
    except Exception as e:  # noqa: BLE001
        return {"status": "error", "message": f"本体写入失败: {e}"}

    return {
        "status": "success",
        "source_doc": source_doc,
        "added_count": added,
        "total_count": len(existing),
        "new_triples": [t for t in new_triples],
        "rejected_count": len(rejected),
        "rejected": rejected,
    }


@mcp.tool
def extract_ontology(text: str, source_doc: str = "未命名政策文本") -> dict:
    """从新政策文本中抽取实体关系三元组，按白名单校验、去重后增量写入 triples.json。返回本次新增数、当前总数与被拒收条目。写入后可用 lookup_ontology 立即检索到，构成"抽取—落库—召回—改判"闭环。"""
    return _extract_ontology(text, source_doc)


# ============================ 工具 4：本体状态（便于演示进化幅度） ============================
def _ontology_stats() -> Dict[str, Any]:
    try:
        triples = _load_triples()
    except Exception as e:  # noqa: BLE001
        return {"status": "error", "error": str(e)}
    by_relation: Dict[str, int] = {}
    by_source: Dict[str, int] = {}
    for t in triples:
        by_relation[t.get("relation", "未标注")] = by_relation.get(t.get("relation", "未标注"), 0) + 1
        s = t.get("source") or "未标注来源"
        by_source[s] = by_source.get(s, 0) + 1
    return {
        "status": "ok",
        "total_count": len(triples),
        "by_relation": by_relation,
        "by_source": by_source,
        "relations_allowed": list(RELATIONS),
    }


@mcp.tool
def ontology_stats() -> dict:
    """返回本体库当前规模、按关系类型与来源文档的分布，用于向用户汇报"进化"进度。"""
    return _ontology_stats()


if __name__ == "__main__":
    print("MCP 服务正在启动...")
    print(f"本体文件: {TRIPLES_FILE}")
    print("端点: http://0.0.0.0:8000/mcp")
    mcp.run(transport="http", host="0.0.0.0", port=8000)