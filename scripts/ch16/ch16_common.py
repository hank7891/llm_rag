"""Ch16 共用工具：讀檔、條號正規化、測試集對照。

只用 Python 標準函式庫，Python 3.9 以上。
"""
from __future__ import annotations

import csv
import json
import re
import sys
from pathlib import Path
from typing import Iterable

# ---------------------------------------------------------------- 讀寫

def load_jsonl(path: str | Path) -> list[dict]:
    rows = []
    with open(path, encoding="utf-8") as f:
        for lineno, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError as e:
                sys.exit(f"{path}:{lineno} JSON 格式錯誤：{e}")
    return rows


def load_many_jsonl(paths: Iterable[str]) -> list[dict]:
    out = []
    for p in paths:
        out.extend(load_jsonl(p))
    return out


def load_csv(path: str | Path) -> list[dict]:
    with open(path, encoding="utf-8-sig", newline="") as f:
        return [{k.strip(): (v or "").strip() for k, v in r.items()} for r in csv.DictReader(f)]


def write_csv(path: str | Path, header: list[str], rows: list[dict]) -> None:
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=header, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)


def qid_of(rec: dict) -> str:
    for k in ("qid", "id"):
        if rec.get(k):
            return str(rec[k])
    raise KeyError(f"找不到題號欄位（qid 或 id）：{list(rec)[:6]}")


def key(rec: dict) -> tuple:
    """(run_id, qid, turn) 唯一鍵。單題 turn 為 None。"""
    t = rec.get("turn")
    return (rec["run_id"], qid_of(rec), int(t) if t not in (None, "") else None)

# ---------------------------------------------------------------- 條號正規化

_DIGIT = {"零": 0, "〇": 0, "一": 1, "二": 2, "兩": 2, "三": 3, "四": 4,
          "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
_UNIT = {"十": 10, "百": 100, "千": 1000}


def cn2int(s: str) -> int:
    """國字數字轉整數：一百二十八、六十三、十、二十。"""
    if s.isdigit():
        return int(s)
    total, cur = 0, 0
    for ch in s:
        if ch in _DIGIT:
            cur = _DIGIT[ch]
        elif ch in _UNIT:
            total += (cur or 1) * _UNIT[ch]
            cur = 0
        else:
            raise ValueError(f"無法轉換：{s}")
    return total + cur


_NUM = r"[0-9０-９零〇一二兩三四五六七八九十百千]+"
_FULL = str.maketrans("０１２３４５６７８９－", "0123456789-")


def norm_article(a) -> str:
    """把各種條號寫法統一成 '63-1' / '23'。

    支援：63-1、第 63-1 條、第63條之1、第六十三條之一、63之1、23。
    無法辨識時回傳去空白後的原字串。
    """
    if a is None:
        return ""
    s = str(a).translate(_FULL).replace(" ", "").replace("　", "")
    m = re.search(rf"({_NUM})(?:條)?(?:之|-)({_NUM})", s)
    if m:
        return f"{cn2int(m.group(1))}-{cn2int(m.group(2))}"
    m = re.search(rf"({_NUM})", s)
    if m:
        return str(cn2int(m.group(1)))
    return s


def norm_doc(d) -> str:
    return re.sub(r"\s+", "", str(d or ""))


def ref_set(items: Iterable[dict]) -> set[tuple[str, str]]:
    return {(norm_doc(i.get("doc")), norm_article(i.get("article"))) for i in items or []}

# ---------------------------------------------------------------- 測試集

def load_testset(path: str | Path) -> dict[str, dict]:
    return {qid_of(r): r for r in load_jsonl(path)}


def retrieval_hit(answer: dict, tq: dict | None) -> str:
    """'all' / 'any' / 'none' / 'na'（無 expected 或被門檻擋下）。"""
    if not tq or not tq.get("expected"):
        return "na"
    if not (answer.get("gate") or {}).get("passed", True):
        return "na"
    exp = ref_set(tq["expected"])
    got = ref_set(answer.get("contexts"))
    inter = exp & got
    if inter == exp:
        return "all"
    return "any" if inter else "none"

# ---------------------------------------------------------------- 引句比對

_PUNCT = str.maketrans({"，": ",", "。": ".", "：": ":", "；": ";", "（": "(", "）": ")",
                        "「": '"', "」": '"', "、": ",", "！": "!", "？": "?"})


def squash(s: str) -> str:
    return re.sub(r"\s+", "", (s or "").translate(_PUNCT).translate(_FULL))


def evidence_ok(quote: str, context_text: str) -> bool:
    q = squash(quote)
    return bool(q) and q in squash(context_text)


def pct(n: int, d: int) -> str:
    return f"{n}/{d}（{n / d:.0%}）" if d else f"{n}/0（—）"
