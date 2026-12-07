#!/usr/bin/env python3
"""分層抽樣校準集，產生人工標註用的 CSV 與閱讀檔。

用法：
  python3 scripts/sample_calibration_set.py \
    --testset tests/rag-set/v2-election/testset.jsonl \
    --answers storage/eval/ch16/answers-G1.jsonl storage/eval/ch16/answers-G2.jsonl \
    --out-dir docs/notes/ch16-calibration

規則：
- 只抽單題、且門檻放行（實際呼叫 LLM）的回答
- 每個 run 抽相同數量；類別依 --priority 順序輪流抽，優先類別先抽到
- 每個 run 內再切 dev／holdout，holdout 兩個 run 各半
- seed 固定，重跑結果相同
"""
from __future__ import annotations

import argparse
import json
import random
from collections import defaultdict
from pathlib import Path

from ch16_common import load_many_jsonl, load_testset, qid_of, write_csv

ANS_HEADER = ["split", "run_id", "qid", "category", "answerable", "answer_type", "correctness",
              "hallucination", "memory_override", "premise", "root_cause", "root_cause_secondary", "note"]
CLAIM_HEADER = ["split", "run_id", "qid", "claim_id", "claim_text", "label", "cited", "citation", "note"]
DEFAULT_PRIORITY = "temporal,confusable,no_answer,false_premise,multi_hop,exact_ref,paraphrase,single"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--testset", required=True)
    ap.add_argument("--answers", nargs="+", required=True)
    ap.add_argument("--n", type=int, default=30)
    ap.add_argument("--holdout", type=int, default=10)
    ap.add_argument("--seed", type=int, default=16)
    ap.add_argument("--priority", default=DEFAULT_PRIORITY)
    ap.add_argument("--out-dir", required=True)
    args = ap.parse_args()

    rng = random.Random(args.seed)
    testset = load_testset(args.testset)
    answers = [a for a in load_many_jsonl(args.answers)
               if a.get("turn") in (None, "") and (a.get("gate") or {}).get("passed", True)]
    runs = sorted({a["run_id"] for a in answers})
    if not runs:
        raise SystemExit("沒有可抽樣的回答（全部被門檻擋下或檔案為空）")
    if args.n % len(runs) or args.holdout % len(runs):
        raise SystemExit(f"--n 與 --holdout 必須能被 run 數 {len(runs)} 整除")
    per_run, hold_per_run = args.n // len(runs), args.holdout // len(runs)
    priority = [c.strip() for c in args.priority.split(",") if c.strip()]

    def cat_of(a: dict) -> str:
        return a.get("category") or (testset.get(qid_of(a)) or {}).get("category", "unknown")

    # 先以「題號」切 dev／holdout，同一題的所有回答只會落在同一邊。
    # 否則 Judge Prompt 在 dev 看過某題，holdout 又出現同一題（不同 Provider 的回答），holdout 就不獨立。
    qids_by_cat: dict[str, list[str]] = defaultdict(list)
    for q in sorted({qid_of(a) for a in answers}):
        qids_by_cat[cat_of(next(a for a in answers if qid_of(a) == q))].append(q)
    hold_qids: set[str] = set()
    ratio = args.holdout / args.n
    for cat in sorted(qids_by_cat):
        qs = qids_by_cat[cat]
        rng.shuffle(qs)
        hold_qids.update(qs[: max(1, round(len(qs) * ratio))] if len(qs) > 1 else [])

    def draw(pool: list[dict], k: int) -> list[dict]:
        by_cat: dict[str, list[dict]] = defaultdict(list)
        for a in sorted(pool, key=qid_of):
            by_cat[cat_of(a)].append(a)
        for lst in by_cat.values():
            rng.shuffle(lst)
        order = priority + sorted(c for c in by_cat if c not in priority)
        chosen: list[dict] = []
        while len(chosen) < k and any(by_cat.get(c) for c in order):
            for c in order:
                if len(chosen) >= k:
                    break
                if by_cat.get(c):
                    chosen.append(by_cat[c].pop())
        return chosen

    picked: list[dict] = []
    for run in runs:
        mine = [a for a in answers if a["run_id"] == run]
        for split, pool, k in (("holdout", [a for a in mine if qid_of(a) in hold_qids], hold_per_run),
                               ("dev", [a for a in mine if qid_of(a) not in hold_qids], per_run - hold_per_run)):
            chosen = draw(pool, k)
            if len(chosen) < k:
                print(f"警告：{run} {split} 只有 {len(chosen)} 筆可抽")
            picked.extend({**a, "split": split} for a in chosen)

    dev_q = {qid_of(a) for a in picked if a["split"] == "dev"}
    hold_q = {qid_of(a) for a in picked if a["split"] == "holdout"}
    assert not dev_q & hold_q, f"dev 與 holdout 題號重疊：{dev_q & hold_q}"

    picked.sort(key=lambda a: (a["split"] != "dev", a["run_id"], qid_of(a)))
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)

    with open(out / "calibration_set.jsonl", "w", encoding="utf-8") as f:
        for a in picked:
            f.write(json.dumps(a, ensure_ascii=False) + "\n")

    ans_rows, claim_rows = [], []
    for a in picked:
        tq = testset.get(qid_of(a), {})
        base = {"split": a["split"], "run_id": a["run_id"], "qid": qid_of(a)}
        ans_rows.append({**base, "category": a.get("category") or tq.get("category", ""),
                         "answerable": a.get("answerable") or tq.get("answerable", "")})
        claim_rows.append({**base, "claim_id": "c1"})
    write_csv(out / "calibration_answers.csv", ANS_HEADER, ans_rows)
    write_csv(out / "calibration_claims.csv", CLAIM_HEADER, claim_rows)

    with open(out / "calibration_view.md", "w", encoding="utf-8") as f:
        f.write(f"# 校準集閱讀檔（seed={args.seed}）\n\n")
        f.write("> 先只看「Context」與「回答」判 Faithfulness；判完再展開「正確性參考」。\n\n")
        for a in picked:
            tq = testset.get(qid_of(a), {})
            f.write(f"---\n\n## [{a['split']}] {a['run_id']} {qid_of(a)}（{a.get('category') or tq.get('category','')}"
                    f"／{a.get('answerable') or tq.get('answerable','')}）\n\n")
            f.write(f"**問題**：{a.get('question') or tq.get('question','')}\n\n### Context\n\n")
            for c in a.get("contexts") or []:
                f.write(f"```\n[{c.get('n')}] {c.get('doc')} 第 {c.get('article')} 條\n{c.get('text','')}\n```\n\n")
            f.write(f"### 回答\n\n{a.get('answer','')}\n\n")
            f.write("<details><summary>正確性參考（判完 Faithfulness 再看）</summary>\n\n")
            for e in tq.get("expected") or []:
                f.write(f"- 標準條文：{e.get('doc')} 第 {e.get('article')} 條\n")
            for i, k in enumerate(tq.get("key_points") or [], 1):
                f.write(f"- k{i}：{k}\n")
            f.write("\n</details>\n\n")

    print(f"抽出 {len(picked)} 筆 → {out}")
    for run in runs:
        rs = [a for a in picked if a["run_id"] == run]
        cats = defaultdict(int)
        for a in rs:
            cats[a.get("category") or testset.get(qid_of(a), {}).get("category", "?")] += 1
        print(f"  {run}: dev {sum(a['split']=='dev' for a in rs)}、holdout {sum(a['split']=='holdout' for a in rs)}；"
              + "、".join(f"{c} {n}" for c, n in sorted(cats.items())))


if __name__ == "__main__":
    main()
