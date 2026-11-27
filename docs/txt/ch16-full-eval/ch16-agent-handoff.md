# Ch16 Agent 交接文件：完整 Evaluation（Faithfulness、引用正確率、LLM-as-Judge）

> 前置：`ch15-done`　｜　分支：`ch16-full-eval`　｜　完成後 tag：`ch16-done`
> 教學背景見 `ch16-教學與執行說明.md`。本文件只寫你要做的事、不做的事、回報格式。

## 1. 目標

建立回答端的評估流程，並用它量出現況：

1. 對 v2 測試集產生 4 組單題回答（G1～G4）與 2 組多輪回答（M1／M2）
2. 實作 LLM-as-Judge，先用使用者的人工標註驗證，通過後評全量
3. 產出評估報告與錯誤歸因報告

**本章不修改任何問答行為。** 你寫的程式都是評估用的指令與 Log 補強。

## 2. 固定設定（不得更改）

| 項目 | 值 |
| --- | --- |
| 測試集 | `tests/rag-set/v2-election/`（Ch15 凍結版） |
| 檢索 | Hybrid（RRF k=60）＋ Reranker 候選 20 → Top 5 |
| 門檻 | Ch15 定案值（從設定讀，不要寫死） |
| System Prompt／Query Rewriting | 現行版本 |
| 回答模型 | Ollama qwen3:8b（think 關閉、num_ctx 8192）、OpenAI 現行設定 |

開始前把以上設定的實際值寫進 `docs/notes/ch16-baseline-config.md`，包含 `ollama show qwen3:8b` 的模型 digest、OpenAI 模型 ID、測試集目錄的 git commit hash。

## 3. 工作項目

### 3.0 預先登記（在產生任何回答之前）

1. 把 `templates/ch16-preregistration.md` 複製到 `docs/notes/`，**內容不要改**，commit
2. 這個 commit 必須早於任何 `answers-*.jsonl` 的產生
→ **停止點 ①（合併下一項一起回報）**

### 3.1 Log 補強

1. 檢查目前問答流程是否保存「實際送進 Prompt 的 Chunk」：編號 `[n]`、chunk_id、法規名稱、條號、**完整文字**
2. 若沒有，在 `rag_query_logs`（或新表）補欄位。只加記錄，不改流程行為
3. 回報：檔案與行號、補了哪些欄位、migration 內容
→ **停止點 ①**

### 3.2 `rag:eval-generate`

```
php artisan rag:eval-generate --set=v2-election --provider=ollama --context=system --run=G1
php artisan rag:eval-generate --set=v2-election --provider=openai --context=system --run=G2
php artisan rag:eval-generate --set=v2-election --provider=ollama --context=oracle --run=G3
php artisan rag:eval-generate --set=v2-election --provider=openai --context=oracle --run=G4
php artisan rag:eval-generate --set=v2-election --provider=ollama --multiturn --run=M1
php artisan rag:eval-generate --set=v2-election --provider=openai --multiturn --run=M2
```

要求：

1. **必須呼叫正式問答流程**（`RagAnswerService`），不得另寫簡化版。Oracle 模式只在「取得 Context」這一步替換來源，其餘相同
2. Oracle Context：依測試集 `expected[].doc`＋`expected[].article` 從 MySQL 取對應 Chunk（一條被切多段時全部取），依 `expected` 順序編號，**繞過門檻**。只跑 `answerable` 為 `yes` 或 `partial` 的題目
3. 被門檻擋下的題目：`gate.passed=false`，`answer` 存系統實際回傳的資料不足訊息，不呼叫 LLM
4. 輸出 `storage/eval/ch16/answers-{run}.jsonl`，一題一行，欄位見 `examples/answers.sample.jsonl`。`contexts[].text` 必須是實際送進 Prompt 的文字
5. 單題只跑 Q01–Q60；多輪跑 Q61–Q80 的連續輸入，每組 S01～S05 開新對話，`turn` 與 `rewritten_query` 都要存
6. 記錄每題 latency 與 token 用量
7. 跑完回報：每組題數、門檻擋下數、平均與 p95 latency、任何錯誤或降級（Reranker 降級、改寫逾時）的次數
→ **停止點 ②**

### 3.3 等待人工標註

使用者執行 `scripts/sample_calibration_set.py` 並親自標註 30 筆。**你不得代為標註、不得修改標註 CSV**。等使用者通知標註完成。
→ **停止點 ③**

### 3.4 `rag:eval-judge`

```
php artisan rag:eval-judge --answers=G1 --mode=verify --claims=docs/notes/calibration_claims.csv --split=dev --prompt=v1
php artisan rag:eval-judge --answers=G1,G2 --mode=full --split=dev --prompt=v1
php artisan rag:eval-judge --answers=G1,G2,G3,G4 --mode=full --prompt=v2
```

要求：

1. Prompt 從 `rubric/judge_prompt_v{N}.md` 讀取，不要寫死在程式裡。複製到 `resources/prompts/judge/`
2. 兩段呼叫：
   - **Faithfulness 段**：輸入＝問題、`contexts`（含 `[n]`）、回答。輸出 Claim 清單與標籤。`verify` 模式改為輸入使用者拆好的 Claim，只判標籤
   - **正確性段**：輸入＝問題、回答、`key_points`、`expected` 條文的 `laws/*.md` 原文。輸出 `key_points` 涵蓋狀態與正確性等級
   - 兩段**不得互相看到對方的參考資料**
3. 輸出必須符合 `rubric/judge_output.schema.json`；不符合時重試 1 次，仍失敗記為 `judge_error`，不得默默略過
4. **引句檢查**：每個 S／C Claim 的 `evidence[].quote`，在對應 `contexts[n].text` 中做子字串比對（比對前去除空白、統一全半形標點）。找不到就設 `evidence_valid=false`
5. Temperature 0；模型不支援時記錄實際使用的參數
6. 每筆輸出記錄 `judge_model`、`judge_prompt_version`、token 用量
7. 輸出 `storage/eval/ch16/judge-{run}-{prompt}.jsonl`，欄位見 `examples/judge.sample.jsonl`
8. 另實作 `--judge-provider=ollama`，以 qwen3:8b（think **開啟**）當 Judge，只用於校準集對照

Prompt 調整流程：

1. 只在 dev 上跑 `scripts/judge_agreement.py --split dev`
2. 回報不一致的 Claim（人工標籤、Judge 標籤、Judge 理由、你的分析）
3. 提出修改建議，**等使用者同意後**才存成下一版。最多到 v3
4. 使用者宣告定版後，在 holdout 跑**一次**。不得在看過 holdout 結果後再改 Prompt
→ **停止點 ④**（附 holdout 的 `judge_agreement.py` 完整輸出）

### 3.5 全量評估

1. 使用者確認 Judge 可用後，對 G1～G4 跑 `--mode=full`
2. 執行：
   ```
   python3 scripts/faithfulness_report.py \
     --testset tests/rag-set/v2-election/testset.jsonl \
     --answers storage/eval/ch16/answers-G{1,2,3,4}.jsonl \
     --judge storage/eval/ch16/judge-G{1,2,3,4}-v{N}.jsonl \
     --pair G1:G2 --pair G1:G3 --pair G2:G4 \
     --out docs/notes/ch16-eval-report.md
   ```
3. 從**不在校準集內**的回答中隨機抽 10 題（固定 seed，寫進報告），列出題號給使用者抽查
→ **停止點 ⑤**

### 3.6 錯誤歸因

1. 對所有「錯誤」「部分正確」或 `hallucination=true` 的回答，依教學文件 3.3 的代碼標主要原因
2. 每一筆都要附證據：
   - R 類：`expected` 條文是否在 contexts 中、Top 5 的法規與條號
   - G 類：哪個 Claim、標籤、對應 Chunk 的相關原文；Oracle 組同題的結果
   - J 類：為什麼認為是評估端的問題
3. 輸出 `docs/notes/ch16-error-analysis.md`，使用者覆核後定稿

### 3.7 多輪

1. 以 M1／M2 跑 Judge（`--mode=full`），Context 用該輪實際 Context
2. 另外列出：每輪的改寫結果、跨輪同一條文的說法是否一致、S03 法規切換時是否沿用前一部法規
3. 輸出 `docs/notes/ch16-multiturn.md`，數字不併入單題報告

### 3.8 收尾

1. `docs/notes/ch16-summary.md`（格式比照 ch00～ch15）
2. backlog：本章發現但沒修的問題逐條列出，標記來源（哪一題、哪一類）
3. README 補「回歸測試」一節：指令、單次耗時、Judge 費用估算
4. 規則補進 CLAUDE.md／AGENTS.md（見第 5 節）
5. commit，打 tag `ch16-done`

## 4. 明確不做

- 不修改 System Prompt、Query Rewriting、CitationResolver、檢索、門檻、Chunking
- 不修改測試集題目、`expected`、`key_points`（發現問題回報，記 J1）
- 不修改使用者的標註 CSV
- 不在使用者同意前更新 Judge Prompt 版本；不在看過 holdout 後再改 Prompt
- 不引入 RAGAS、DeepEval 等評估套件
- 不把 Judge 接到線上問答流程
- 不把不同 Judge 版本、不同 Context 來源、單題與多輪的數字混在同一張表比高低
- 不從網路補資料；標準答案以 `laws/*.md` 為準

## 5. 要補進 CLAUDE.md／AGENTS.md 的規則

```
- 評估用的回答一律透過 RagAnswerService 產生，不得另寫簡化流程
- Judge 評估使用的 Context 必須取自回答當下的 Log，不得重新檢索
- Judge Prompt 以檔案版本管理（resources/prompts/judge/），任何 Judge 數字都要附 Prompt 版本與模型 ID
- 人工標註檔（calibration_*.csv）只能由使用者修改
- 評估報告一律先寫題數再寫百分比；題數少於 10 的類別只逐題描述
```

## 6. 回報格式

每個停止點都用這個結構：

1. **做了什麼**（3～5 行）
2. **結果**（表格，附原始輸出檔路徑）
3. **意外發現**（與預期不同、或看起來正常但可疑的地方）
4. **需要你決定的事**（選項＋各自代價，附你的建議與理由）
5. **我沒做的事**（依本文件第 4 節刻意跳過的項目，若有）
