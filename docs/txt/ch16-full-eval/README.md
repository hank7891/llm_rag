# Ch16 完整 Evaluation 交付包

前置：`ch15-done`（需要 Ch15 凍結的 v2 測試集與定案門檻 T15）

## 使用順序

| 步驟 | 誰 | 做什麼 | 用到的檔案 |
| --- | --- | --- | --- |
| 1 | 你 | 讀教學說明，決定是否照這個設計走 | `ch16-教學與執行說明.md` |
| 2 | 你 | 填預先登記的空格（T15、測試集 commit、第 6 節預測） | `templates/ch16-preregistration.md` |
| 3 | 你 → Agent | 交接；把 `rubric/`、`templates/`、`scripts/` 複製進專案 | `ch16-agent-handoff.md` |
| 4 | Agent | 預先登記 commit、補 Log、產生 G1～G4／M1～M2 回答 | 停止點 ①② |
| 5 | 你 | 抽校準集並親自標註 30 筆（約 2～3 小時） | `scripts/sample_calibration_set.py`、`rubric/ch16-評分規範.md` |
| 6 | Agent | 實作 Judge，在 dev 上調 Prompt，最後跑一次 holdout | `rubric/judge_prompt_v1.md`、`scripts/judge_agreement.py` |
| 7 | 你 | 依 holdout 結果決定 Judge 是否可用 | 停止點 ④ |
| 8 | Agent | 全量評估、錯誤歸因、多輪 | `scripts/faithfulness_report.py` |
| 9 | 你 | 抽查 10 題、覆核歸因、寫心得 | 停止點 ⑤ |

## 腳本

只用 Python 標準函式庫（3.9 以上），不需安裝套件。三支都已用合成資料（60 題 × 4 組）跑過。

```bash
# 抽校準集：產生 calibration_set.jsonl、兩份標註 CSV、閱讀檔 calibration_view.md
python3 scripts/sample_calibration_set.py --testset <testset.jsonl> \
  --answers answers-G1.jsonl answers-G2.jsonl --out-dir docs/notes/ch16-calibration

# Judge 一致性（dev 調 Prompt 用；holdout 只跑一次）
python3 scripts/judge_agreement.py --split dev \
  --human-answers docs/notes/ch16-calibration/calibration_answers.csv \
  --human-claims  docs/notes/ch16-calibration/calibration_claims.csv \
  --answers answers-G1.jsonl answers-G2.jsonl \
  --judge-verify judge-cal-verify-v1.jsonl --judge-full judge-cal-full-v1.jsonl

# 全量報告
python3 scripts/faithfulness_report.py --testset <testset.jsonl> \
  --answers answers-G{1,2,3,4}.jsonl --judge judge-G{1,2,3,4}-v2.jsonl \
  --pair G1:G2 --pair G1:G3 --pair G2:G4 --out docs/notes/ch16-eval-report.md
```

先用 `examples/` 試跑，看輸出長什麼樣子：

```bash
python3 scripts/faithfulness_report.py --testset examples/testset.sample.jsonl \
  --answers examples/answers.sample.jsonl --judge examples/judge.sample.jsonl --pair G1:G2
```

## 要先對齊的地方

- **測試集欄位**：腳本讀 `id`（或 `qid`）、`category`、`answerable`、`question`、`expected[].doc`、`expected[].article`、`key_points`。Ch15 的 `.jsonl` 若欄位名稱不同，請 Agent 寫轉換，不要改測試集
- **條號**：`expected` 與 `contexts` 的條號會正規化後比對（`63-1`、`第63條之1`、`第六十三條之一` 都視為同一條）
- **範例檔**：`examples/` 的 Q40 用的是公民投票法第 23 條現行條文（114-12-03 修正）；Q52 是無答案題。其他欄位值（分數、latency）是示意
- **題號**：沿用 Ch15 審閱稿的 Q01–Q80。若你的定稿版題號不同，教學說明裡引用的題號（Q40、Q52 等）要跟著改
