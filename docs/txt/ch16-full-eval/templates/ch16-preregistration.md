# Ch16 預先登記

> 這份文件必須在產生任何 `answers-*.jsonl` 之前 commit。commit 後不得修改；確有必要修改，另開 `ch16-preregistration-amendment.md` 寫明原因與時間，原文保留。

- 登記日期：____
- 測試集：`tests/rag-set/v2-election/`，commit ____
- 評分規範版本：v1
- 門檻 T15：____

## 1. 實驗組

| 組 | Provider | Context | 題目 |
| --- | --- | --- | --- |
| G1 | Ollama qwen3:8b | 系統檢索 | Q01–Q60 |
| G2 | OpenAI | 系統檢索 | Q01–Q60 |
| G3 | Ollama qwen3:8b | Oracle | yes＋partial |
| G4 | OpenAI | Oracle | yes＋partial |
| M1／M2 | Ollama／OpenAI | 系統檢索＋改寫 | Q61–Q80 |

允許的比較：G1↔G2、G1↔G3、G2↔G4。其他組合不比較。

## 2. 指標定義

- Faithfulness = S ÷（S＋C＋U），N 不計；每個回答一個值，報告平均與「Faithfulness < 1 的回答數」
- 幻覺：回答中至少一個 C 或 U
- 正確性：full／partial／wrong／refusal，依評分規範 v1 第四節
- 引用精確率 = citation 為 ok 的 Claim ÷ 有附 [n] 的 Claim
- 引用覆蓋率 = 有附 [n] 的 S／C／U Claim ÷ 全部 S／C／U Claim
- 系統拒答與生成端拒答分開計算

## 3. 校準集

- 30 個回答，從 G1、G2 分層抽樣，seed = 16
- dev 20、holdout 10
- Judge Prompt 只依 dev 調整，最多 v3；定版後 holdout 只跑一次

## 4. Judge 驗收標準（holdout）

| # | 項目 | 標準 |
| --- | --- | --- |
| 1 | 驗證層 Claim 標籤一致率 | ≥ 85% |
| 2 | 驗證層 Cohen's κ | ≥ 0.6 |
| 3 | 回答層級幻覺偵測召回率 | ≥ 90% |
| 4 | 人工 C／U、Judge S 的 Claim | 逐條列出並說明 |
| 5 | 分 Provider 一致率差距 | ≤ 10 個百分點 |
| 6 | 引句失效率 | ≤ 5% |

未通過時不放寬標準，改走：重新抽 holdout、換 Judge 模型、或改為部分人工評估。

## 5. 報告規則

- 先寫題數再寫百分比
- 題數少於 10 的類別只逐題描述
- 兩組比較只報告不一致對（A 對 B 錯、A 錯 B 對）的題數與題號
- 所有 Judge 產生的數字附 Judge 模型 ID、Prompt 版本、holdout 一致率

## 6. 我預期會看到的結果（寫下來，之後對照）

> 這一節由你自己填。寫下預測，可以檢查自己的直覺準不準。

- G1 與 G2 的 Faithfulness 差距：____
- 最多幻覺的類別：____
- 檢索端 vs 生成端歸因比例：____
- 記憶覆寫會出現在哪幾題：____
