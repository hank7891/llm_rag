#!/usr/bin/env python3
"""Judge 與人工標註的一致性。

用法：
  python3 scripts/judge_agreement.py \
    --human-answers docs/notes/ch16-calibration/calibration_answers.csv \
    --human-claims  docs/notes/ch16-calibration/calibration_claims.csv \
    --answers storage/eval/ch16/answers-G1.jsonl storage/eval/ch16/answers-G2.jsonl \
    --judge-verify storage/eval/ch16/judge-cal-verify-v1.jsonl \
    --judge-full   storage/eval/ch16/judge-cal-full-v1.jsonl \
    --split dev --out docs/notes/ch16-judge-agreement-dev-v1.md

兩層：
  驗證層（--judge-verify，mode=verify）：同一批人工拆好的 Claim，比對 S/C/U/N 標籤
  端到端層（--judge-full，mode=full）：只比回答層級結論（有無幻覺、正確性）
驗收標準預設值對應預先登記第 4 節，可用參數調整，但改了要在報告中說明。
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict

from ch16_common import evidence_ok, key, load_csv, load_many_jsonl, pct, qid_of

LABELS = ["S", "C", "U", "N"]


def kappa(pairs: list[tuple[str, str]]) -> float | None:
    n = len(pairs)
    if not n:
        return None
    po = sum(a == b for a, b in pairs) / n
    ca, cb = Counter(a for a, _ in pairs), Counter(b for _, b in pairs)
    pe = sum(ca[l] * cb[l] for l in set(ca) | set(cb)) / (n * n)
    return 1.0 if pe == 1 else (po - pe) / (1 - pe)


def yn(v: str) -> bool | None:
    v = (v or "").strip().upper()
    return True if v in ("Y", "YES", "TRUE", "1") else False if v in ("N", "NO", "FALSE", "0") else None


def human_key(r: dict) -> tuple:
    return (r["run_id"], r["qid"], None)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--human-answers", required=True)
    ap.add_argument("--human-claims", required=True)
    ap.add_argument("--answers", nargs="+", required=True, help="原始回答，用來驗證 Judge 引句")
    ap.add_argument("--judge-verify", nargs="*", default=[])
    ap.add_argument("--judge-full", nargs="*", default=[])
    ap.add_argument("--split", choices=["dev", "holdout", "all"], required=True)
    ap.add_argument("--min-agree", type=float, default=0.85)
    ap.add_argument("--min-kappa", type=float, default=0.6)
    ap.add_argument("--min-halluc-recall", type=float, default=0.9)
    ap.add_argument("--max-provider-gap", type=float, default=0.10)
    ap.add_argument("--max-invalid-evidence", type=float, default=0.05)
    ap.add_argument("--out")
    args = ap.parse_args()

    def in_split(r): return args.split == "all" or r.get("split") == args.split

    h_ans = {human_key(r): r for r in load_csv(args.human_answers) if in_split(r)}
    h_claims = [r for r in load_csv(args.human_claims) if in_split(r) and r.get("label")]
    if not h_ans:
        raise SystemExit(f"split={args.split} 沒有人工標註")
    contexts = {key(a): {c["n"]: c.get("text", "") for c in a.get("contexts") or []}
                for a in load_many_jsonl(args.answers)}

    L: list[str] = []
    p = L.append
    p(f"# Judge 一致性報告（split={args.split}）\n")
    p(f"- 人工標註：回答 {len(h_ans)} 筆、Claim {len(h_claims)} 條")
    checks: list[tuple[str, str, bool | None]] = []

    # ------------------------------------------------ 驗證層
    jv = [j for j in load_many_jsonl(args.judge_verify) if key(j) in h_ans] if args.judge_verify else []
    if jv:
        jmodels = sorted({f"{j.get('judge_model')} / {j.get('judge_prompt_version')}" for j in jv})
        p(f"- 驗證層 Judge：{'、'.join(jmodels)}\n")
        jl = {}
        for j in jv:
            for c in ((j.get("faithfulness") or {}).get("claims") or []):
                jl[(j["run_id"], qid_of(j), c["id"])] = c
        pairs, missing, by_run = [], [], defaultdict(list)
        lenient, disagree = [], []
        for h in h_claims:
            k = (h["run_id"], h["qid"], h["claim_id"])
            c = jl.get(k)
            if not c:
                missing.append(k)
                continue
            hl, jlab = h["label"].upper(), c["label"]
            pairs.append((hl, jlab))
            by_run[h["run_id"]].append(hl == jlab)
            if hl != jlab:
                disagree.append((h, c))
                if hl in ("C", "U") and jlab == "S":
                    lenient.append((h, c))
        agree = sum(a == b for a, b in pairs)
        kp = kappa(pairs)
        p("## 1. 驗證層（同一批 Claim 比標籤）\n")
        p(f"- 一致率：{pct(agree, len(pairs))}")
        p(f"- Cohen's κ：{kp:.3f}" if kp is not None else "- Cohen's κ：—")
        if missing:
            p(f"- **Judge 缺少 {len(missing)} 條 Claim**（Claim 編號對不上，驗證模式不應增刪 Claim）："
              + "、".join("/".join(map(str, m)) for m in missing[:10]))
        p("\n混淆矩陣（列＝人工，欄＝Judge）\n")
        cm = Counter(pairs)
        p("| 人工＼Judge | " + " | ".join(LABELS) + " | 合計 |")
        p("| --- |" + " --- |" * (len(LABELS) + 1))
        for a in LABELS:
            row = [cm[(a, b)] for b in LABELS]
            p(f"| **{a}** | " + " | ".join(str(x) for x in row) + f" | {sum(row)} |")
        p("\n分 Provider（run）一致率\n")
        rates = {}
        for run, lst in sorted(by_run.items()):
            rates[run] = sum(lst) / len(lst) if lst else 0
            p(f"- {run}：{pct(sum(lst), len(lst))}")
        gap = (max(rates.values()) - min(rates.values())) if len(rates) > 1 else 0.0
        p(f"\n### 人工 C／U、Judge 判 S（放水，逐條檢查）\n")
        if lenient:
            p("| run | 題號 | Claim | 人工 | Judge | Judge 理由 | 人工備註 |")
            p("| --- | --- | --- | --- | --- | --- | --- |")
            for h, c in lenient:
                p(f"| {h['run_id']} | {h['qid']} | {h['claim_id']} {h['claim_text']} | {h['label']} | S "
                  f"| {c.get('reason','')} | {h.get('note','')} |")
        else:
            p("無。")
        p(f"\n### 全部不一致（{len(disagree)} 條）\n")
        if disagree:
            p("| run | 題號 | Claim | 人工 | Judge | Judge 理由 |")
            p("| --- | --- | --- | --- | --- | --- |")
            for h, c in disagree:
                p(f"| {h['run_id']} | {h['qid']} | {h['claim_id']} {h['claim_text']} | {h['label']} "
                  f"| {c['label']} | {c.get('reason','')} |")
        n = len(pairs)
        checks += [
            ("1 Claim 標籤一致率", f"{agree}/{n}，標準 ≥ {args.min_agree:.0%}", (agree / n >= args.min_agree) if n else None),
            ("2 Cohen's κ", f"{kp:.3f}，標準 ≥ {args.min_kappa}" if kp is not None else "—",
             (kp >= args.min_kappa) if kp is not None else None),
            ("4 人工 C/U、Judge S", f"{len(lenient)} 條（見上表）", None),
            ("5 Provider 一致率差距", f"{gap:.0%}，標準 ≤ {args.max_provider_gap:.0%}",
             (gap <= args.max_provider_gap) if len(rates) > 1 else None),
        ]
    else:
        p("\n（未提供 --judge-verify，略過驗證層）\n")

    # ------------------------------------------------ 端到端層
    jf = [j for j in load_many_jsonl(args.judge_full) if key(j) in h_ans] if args.judge_full else []
    if jf:
        jmodels = sorted({f"{j.get('judge_model')} / {j.get('judge_prompt_version')}" for j in jf})
        p(f"\n## 2. 端到端層（Judge 自行拆 Claim）\n\n- Judge：{'、'.join(jmodels)}\n")
        hc_by_ans = defaultdict(list)
        for h in h_claims:
            hc_by_ans[(h["run_id"], h["qid"], None)].append(h["label"].upper())
        tp = fn = fp = tn = 0
        miss_list, fp_list, corr_pairs, mismatch_note = [], [], [], []
        ev_total = ev_bad = 0
        ev_bad_list = []
        for j in jf:
            k = key(j)
            h = h_ans[k]
            h_hal = yn(h.get("hallucination"))
            derived = any(l in ("C", "U") for l in hc_by_ans.get(k, []))
            if h_hal is None:
                h_hal = derived
            elif hc_by_ans.get(k) and h_hal != derived:
                mismatch_note.append(f"{k[0]} {k[1]}：hallucination 欄={h.get('hallucination')}，Claim 推導={'Y' if derived else 'N'}")
            claims = (j.get("faithfulness") or {}).get("claims") or []
            j_hal = any(c["label"] in ("C", "U") for c in claims)
            if h_hal and j_hal: tp += 1
            elif h_hal and not j_hal: fn += 1; miss_list.append(k)
            elif not h_hal and j_hal: fp += 1; fp_list.append(k)
            else: tn += 1
            hc = h.get("correctness", "").lower()
            jc = ((j.get("correctness") or {}).get("correctness") or "").lower()
            if hc and jc:
                corr_pairs.append((hc, jc))
            ctx = contexts.get(k, {})
            for c in claims:
                if c["label"] not in ("S", "C"):
                    continue
                for e in c.get("evidence") or []:
                    ev_total += 1
                    if not evidence_ok(e.get("quote", ""), ctx.get(e.get("n"), "")):
                        ev_bad += 1
                        ev_bad_list.append((k, c["id"], e.get("n"), e.get("quote", "")))
        pos = tp + fn
        recall = tp / pos if pos else None
        p("### 幻覺偵測（回答層級）\n")
        p("| | Judge 有幻覺 | Judge 無幻覺 |")
        p("| --- | --- | --- |")
        p(f"| **人工有幻覺** | {tp} | {fn} |")
        p(f"| **人工無幻覺** | {fp} | {tn} |")
        p(f"\n- 召回率（人工有幻覺被 Judge 抓到）：{pct(tp, pos)}")
        p(f"- 精確率（Judge 說有幻覺且人工同意）：{pct(tp, tp + fp)}")
        if miss_list:
            p("- **漏抓**：" + "、".join(f"{r} {q}" for r, q, _ in miss_list))
        if fp_list:
            p("- 誤報：" + "、".join(f"{r} {q}" for r, q, _ in fp_list))
        if mismatch_note:
            p("\n人工標註內部不一致（hallucination 欄與 Claim 標籤推導不同，請確認）：\n")
            for m in mismatch_note:
                p(f"- {m}")
        if corr_pairs:
            ag = sum(a == b for a, b in corr_pairs)
            p(f"\n### 正確性等級\n\n- 一致率：{pct(ag, len(corr_pairs))}；κ：{kappa(corr_pairs):.3f}")
            cats = ["full", "partial", "wrong", "refusal"]
            cm = Counter(corr_pairs)
            p("\n| 人工＼Judge | " + " | ".join(cats) + " |")
            p("| --- |" + " --- |" * len(cats))
            for a in cats:
                p(f"| **{a}** | " + " | ".join(str(cm[(a, b)]) for b in cats) + " |")
        p(f"\n### 引句驗證\n\n- 失效：{pct(ev_bad, ev_total)}")
        for k, cid, n, q in ev_bad_list[:20]:
            p(f"  - {k[0]} {k[1]} {cid} → [{n}]「{q}」")
        checks += [
            ("3 幻覺偵測召回率", f"{tp}/{pos}，標準 ≥ {args.min_halluc_recall:.0%}",
             (recall >= args.min_halluc_recall) if recall is not None else None),
            ("6 引句失效率", f"{ev_bad}/{ev_total}，標準 ≤ {args.max_invalid_evidence:.0%}",
             (ev_bad / ev_total <= args.max_invalid_evidence) if ev_total else None),
        ]
    else:
        p("\n（未提供 --judge-full，略過端到端層）\n")

    # ------------------------------------------------ 驗收
    p("\n## 3. 驗收對照（預先登記第 4 節）\n")
    if args.split != "holdout":
        p("> 目前是 dev／all，僅供調整 Prompt 參考。是否採用 Judge 以 holdout 為準。\n")
    p("| 項目 | 結果 | 判定 |")
    p("| --- | --- | --- |")
    for name, val, ok in sorted(checks):
        p(f"| {name} | {val} | {'通過' if ok else '未通過' if ok is False else '人工判讀'} |")

    text = "\n".join(L) + "\n"
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text)
        print(f"→ {args.out}")
    print(text)


if __name__ == "__main__":
    main()
