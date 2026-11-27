#!/usr/bin/env python3
"""全量評估彙整：總表、分類別、四象限、成對比較。

用法：
  python3 scripts/faithfulness_report.py \
    --testset tests/rag-set/v2-election/testset.jsonl \
    --answers storage/eval/ch16/answers-G{1,2,3,4}.jsonl \
    --judge   storage/eval/ch16/judge-G{1,2,3,4}-v2.jsonl \
    --pair G1:G2 --pair G1:G3 --pair G2:G4 \
    --out docs/notes/ch16-eval-report.md

只處理單題（turn 為空）。多輪請另外處理，不要混進來。
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from statistics import mean

from ch16_common import evidence_ok, key, load_many_jsonl, load_testset, pct, qid_of, retrieval_hit

CORR = ["full", "partial", "wrong", "refusal"]


class Row:
    """一題在一個 run 的評估結果。"""

    def __init__(self, a: dict, j: dict | None, tq: dict):
        self.a, self.j, self.tq = a, j, tq
        self.qid = qid_of(a)
        self.run = a["run_id"]
        self.cat = a.get("category") or tq.get("category", "unknown")
        self.answerable = a.get("answerable") or tq.get("answerable", "yes")
        self.blocked = not (a.get("gate") or {}).get("passed", True)
        self.judge_error = bool(j and j.get("judge_error")) or (not self.blocked and j is None)
        f = (j or {}).get("faithfulness") or {}
        c = (j or {}).get("correctness") or {}
        self.claims = f.get("claims") or []
        self.answer_type = "refusal" if self.blocked else f.get("answer_type", "")
        self.correctness = "refusal" if self.blocked else c.get("correctness", "")
        self.premise = c.get("premise", "na")
        self.memory_override = bool(c.get("memory_override"))
        scored = [x for x in self.claims if x["label"] in ("S", "C", "U")]
        self.faith = (sum(x["label"] == "S" for x in scored) / len(scored)) if scored else None
        self.halluc = any(x["label"] in ("C", "U") for x in self.claims)
        self.hit = retrieval_hit(a, tq)

    @property
    def ok(self) -> bool:
        if self.answerable == "no":
            return self.correctness == "refusal" or self.answer_type == "refusal"
        return self.correctness == "full"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--testset", required=True)
    ap.add_argument("--answers", nargs="+", required=True)
    ap.add_argument("--judge", nargs="+", required=True)
    ap.add_argument("--pair", action="append", default=[], help="A:B，例如 G1:G2")
    ap.add_argument("--small", type=int, default=10, help="題數少於此值的類別逐題描述")
    ap.add_argument("--out")
    args = ap.parse_args()

    testset = load_testset(args.testset)
    answers = [a for a in load_many_jsonl(args.answers) if a.get("turn") in (None, "")]
    judges = {key(j): j for j in load_many_jsonl(args.judge) if j.get("turn") in (None, "")}
    rows = [Row(a, judges.get(key(a)), testset.get(qid_of(a), {})) for a in answers]
    runs = sorted({r.run for r in rows})
    by_run = {run: [r for r in rows if r.run == run] for run in runs}
    ctx = {key(a): {c["n"]: c.get("text", "") for c in a.get("contexts") or []} for a in answers}

    L: list[str] = []
    p = L.append
    jmeta = sorted({f"{j.get('judge_model')} / {j.get('judge_prompt_version')}" for j in judges.values()})
    p("# Ch16 評估報告\n")
    p(f"- Judge：{'、'.join(jmeta) or '—'}（數字為 Judge 估計值，請對照 holdout 一致率）")
    p(f"- 組別：{'、'.join(f'{r}（{len(by_run[r])} 題）' for r in runs)}\n")

    # ------------------------------------------------ 1. 總表
    p("## 1. 總表\n")
    hdr = ["指標"] + runs
    p("| " + " | ".join(hdr) + " |")
    p("|" + " --- |" * len(hdr))

    def line(name, fn):
        p(f"| {name} | " + " | ".join(fn(by_run[r]) for r in runs) + " |")

    def called(rs): return [r for r in rs if not r.blocked and not r.judge_error]

    line("題數", lambda rs: str(len(rs)))
    line("門檻擋下：有答案題（誤擋）", lambda rs: str(sum(r.blocked and r.answerable != "no" for r in rs)))
    line("門檻擋下：無答案題（正確）", lambda rs: pct(sum(r.blocked and r.answerable == "no" for r in rs),
                                               sum(r.answerable == "no" for r in rs)))
    line("Judge 失敗", lambda rs: str(sum(r.judge_error for r in rs)))

    def faith_mean(rs):
        v = [r.faith for r in called(rs) if r.faith is not None]
        return f"{mean(v):.3f}（n={len(v)}）" if v else "—"

    line("Faithfulness 平均", faith_mean)
    line("Faithfulness < 1 的回答", lambda rs: pct(sum(r.faith is not None and r.faith < 1 for r in called(rs)),
                                                sum(r.faith is not None for r in called(rs))))
    line("有幻覺的回答", lambda rs: pct(sum(r.halluc for r in called(rs)), len(called(rs))))
    line("記憶覆寫", lambda rs: str(sum(r.memory_override for r in called(rs))))
    for c in CORR:
        line(f"正確性 {c}（有答案題）",
             lambda rs, c=c: pct(sum(r.correctness == c for r in rs if r.answerable != "no"),
                                 sum(r.answerable != "no" for r in rs)))

    def cit(rs, kind):
        cl = [c for r in called(rs) for c in r.claims if c["label"] in ("S", "C", "U")]
        withn = [c for c in cl if c.get("cited")]
        if kind == "prec":
            return pct(sum(c.get("citation") == "ok" for c in withn), len(withn))
        if kind == "cov":
            return pct(len(withn), len(cl))
        return str(sum(c.get("citation") == "wrong_law" for c in withn))

    line("引用精確率", lambda rs: cit(rs, "prec"))
    line("引用覆蓋率", lambda rs: cit(rs, "cov"))
    line("錯法規引用（次）", lambda rs: cit(rs, "law"))
    line("無答案題放行後：模型拒答", lambda rs: pct(sum(r.answer_type == "refusal" for r in called(rs) if r.answerable == "no"),
                                              sum(r.answerable == "no" for r in called(rs))))
    line("有答案題：模型拒答（G5 候選）", lambda rs: str(sum(r.answer_type == "refusal" for r in called(rs) if r.answerable == "yes")))
    line("partial 題有說出缺口", lambda rs: pct(sum(r.answer_type == "partial_with_gap" for r in called(rs) if r.answerable == "partial"),
                                            sum(r.answerable == "partial" for r in called(rs))))

    def premise(rs):
        c = Counter(r.premise for r in called(rs) if r.cat == "false_premise")
        return "、".join(f"{k} {v}" for k, v in sorted(c.items())) or "—"

    line("錯誤前提處理", premise)

    def ev(rs):
        tot = bad = 0
        for r in called(rs):
            cx = ctx.get(key(r.a), {})
            for c in r.claims:
                if c["label"] in ("S", "C"):
                    for e in c.get("evidence") or []:
                        tot += 1
                        bad += not evidence_ok(e.get("quote", ""), cx.get(e.get("n"), ""))
        return pct(bad, tot)

    line("Judge 引句失效", ev)

    # ------------------------------------------------ 2. 分類別
    p("\n## 2. 分類別（只列題數，不算百分比）\n")
    cats = sorted({r.cat for r in rows})
    for run in runs:
        p(f"### {run}\n")
        p("| 類別 | 題數 | 擋下 | 有幻覺 | full | partial | wrong | refusal | Faith 平均 |")
        p("| --- | --- | --- | --- | --- | --- | --- | --- | --- |")
        for cat in cats:
            rs = [r for r in by_run[run] if r.cat == cat]
            if not rs:
                continue
            cc = Counter(r.correctness for r in rs)
            fv = [r.faith for r in called(rs) if r.faith is not None]
            faith = f"{mean(fv):.2f}" if fv else "—"
            p(f"| {cat} | {len(rs)} | {sum(r.blocked for r in rs)} | {sum(r.halluc for r in called(rs))} | "
              + " | ".join(str(cc[c]) for c in CORR) + f" | {faith} |")
        small = [c for c in cats if 0 < sum(r.cat == c for r in by_run[run]) < args.small]
        if small:
            p("\n逐題（小類別）：\n")
            for cat in small:
                items = sorted((r for r in by_run[run] if r.cat == cat), key=lambda r: r.qid)
                p(f"- **{cat}**：" + "；".join(
                    f"{r.qid} {r.correctness or '?'}{'／幻覺' if r.halluc else ''}{'／記憶覆寫' if r.memory_override else ''}"
                    for r in items))
        p("")

    # ------------------------------------------------ 3. 四象限
    p("## 3. 四象限：檢索命中 × 回答完全正確（有答案題、門檻放行）\n")
    for run in runs:
        rs = [r for r in called(by_run[run]) if r.answerable != "no" and r.hit != "na"]
        if not rs:
            continue
        q = defaultdict(list)
        for r in rs:
            q[(r.hit != "none", r.correctness == "full")].append(r.qid)
        p(f"### {run}\n")
        p("| | 完全正確 | 非完全正確 |")
        p("| --- | --- | --- |")
        p(f"| **命中（任一 expected 在 Context）** | {len(q[(True, True)])} | {len(q[(True, False)])} |")
        p(f"| **未命中** | {len(q[(False, True)])} | {len(q[(False, False)])} |")
        if q[(False, True)]:
            p(f"\n- 未命中卻完全正確（可能靠記憶，逐題確認 Faithfulness）：{'、'.join(sorted(q[(False, True)]))}")
        if q[(True, False)]:
            p(f"- 命中但未完全正確（生成端候選）：{'、'.join(sorted(q[(True, False)]))}")
        p("")

    # ------------------------------------------------ 4. 成對比較
    if args.pair:
        p("## 4. 成對比較（只看不一致對）\n")
        p("「對」的定義：有答案題 correctness=full；無答案題為拒答（含門檻擋下）。\n")
    for pr in args.pair:
        a, b = pr.split(":")
        ra = {r.qid: r for r in by_run.get(a, [])}
        rb = {r.qid: r for r in by_run.get(b, [])}
        common = sorted(set(ra) & set(rb))
        ab = [q for q in common if ra[q].ok and not rb[q].ok]
        ba = [q for q in common if not ra[q].ok and rb[q].ok]
        ha = [q for q in common if ra[q].halluc and not rb[q].halluc]
        hb = [q for q in common if not ra[q].halluc and rb[q].halluc]
        p(f"### {a} vs {b}（共同 {len(common)} 題）\n")
        p(f"| | 題數 | 題號 |")
        p("| --- | --- | --- |")
        p(f"| {a} 對、{b} 錯 | {len(ab)} | {'、'.join(ab) or '—'} |")
        p(f"| {a} 錯、{b} 對 | {len(ba)} | {'、'.join(ba) or '—'} |")
        p(f"| 只有 {a} 幻覺 | {len(ha)} | {'、'.join(ha) or '—'} |")
        p(f"| 只有 {b} 幻覺 | {len(hb)} | {'、'.join(hb) or '—'} |")
        p(f"\n兩邊都對 {sum(ra[q].ok and rb[q].ok for q in common)} 題、兩邊都錯 {sum(not ra[q].ok and not rb[q].ok for q in common)} 題。"
          "不一致對合計 3 題以內，不宜解讀為差異。\n")

    # ------------------------------------------------ 5. 需要人工看的
    p("## 5. 需要人工確認\n")
    errs = [f"{r.run} {r.qid}" for r in rows if r.judge_error]
    p(f"- Judge 失敗：{'、'.join(errs) or '無'}")
    mo = [f"{r.run} {r.qid}" for r in rows if r.memory_override]
    p(f"- 記憶覆寫：{'、'.join(mo) or '無'}")
    wl = sorted({f"{r.run} {r.qid}" for r in rows for c in r.claims if c.get("citation") == "wrong_law"})
    p(f"- 錯法規引用：{'、'.join(wl) or '無'}")

    text = "\n".join(L) + "\n"
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text)
        print(f"→ {args.out}")
    print(text)


if __name__ == "__main__":
    main()
