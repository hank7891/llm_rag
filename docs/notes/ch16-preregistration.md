# Ch16 預先登記

> 這份文件必須在產生任何 `answers-*.jsonl` 之前 commit。commit 後不得修改；確有必要修改，另開 `ch16-preregistration-amendment.md` 寫明原因與時間，原文保留。

- 登記日期：2026-11-24
- 測試集：`tests/rag-set/v2.1-election/`，commit 96bd4f1；Ch16 轉換檔 `tests/rag-set/ch16/testset.jsonl` 與本檔同一個 commit（使用者裁定改用 v2.1，見第 7 節）
- 評分規範版本：v1
- Judge 模型：OpenAI `gpt-5.4-2026-03-05`，temperature 0，推理維持預設（不推理），整章固定（見第 7 節第 9 項）
- 門檻 T15：0.55（bge-m3）

## 1. 實驗組

| 組 | Provider | Context | 題目 |
| --- | --- | --- | --- |
| G1 | Ollama qwen3:8b | 系統檢索 | Q01–Q60 |
| G2 | OpenAI | 系統檢索 | Q01–Q60 |
| G3 | Ollama qwen3:8b | Oracle | yes＋partial |
| G4 | OpenAI | Oracle | yes＋partial |
| M1／M2 | Ollama／OpenAI | 系統檢索＋改寫 | Q61–Q80（另跑 S06 Q81–Q83，分開列） |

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

- G1 與 G2 的 Faithfulness 差距：地端（G1）明顯較低，幻覺較多
- 最多幻覺的類別：無答案題（被門檻放行後硬答）
- 檢索端 vs 生成端歸因比例：大多是生成端
- 記憶覆寫會出現在哪幾題：未預測
- Judge 能否通過驗收：預測無法通過

## 7. 與交付包範本不同之處（使用者裁定，2026-11-24）

以下是登記前已確認的調整，不是看過結果後的修改。

1. **測試集用 v2.1**：與 v2 只差 Q58（no → partial），Q58 因此列入 G3／G4。Q01～Q60：yes 50、partial 4、no 6
2. **key_points 由判讀要點拆出**：Q01～Q60 沒有 `key_points` 欄位，由 `build_testset.py` 從 `expected_answer`（題庫判讀要點）拆出；評分提醒放 `grading_notes`，Judge v1 不讀。每一項都必須是判讀要點原文的子字串（程式檢查），不從 `laws/*.md` 補內容。使用者已逐題審閱（`ch16-keypoints-review.md`）：key_points 只放題目所問的內容，補充資訊與重述題目前提的句子移到 grading_notes。Q29 要點較粗，報告中標註「正確性判定可信度較低」；Q40 不補「不是固定日期」，記為 J1 候選；Q82、Q83 沒有 key_points，正確性不評，grading_notes 供多輪報告人工檢查改寫與引用
3. **G1、G2 各跑 a、b 兩輪**：**a 輪是主結果**；校準集、四象限、成對比較都只用 a 輪。b 輪只回報兩輪結論不一致的題號（正確性等級或有無幻覺不同）。G3、G4 各跑一次
4. **多輪走真實對話路徑**：每組開新對話，歷史是該組模型自己的回答。M1／M2 的歷史不同，**不是單一變因比較**；也不能和 Ch13／Ch15 的固定歷史結果比較。S06（Q81～Q83）一併執行，分開列
5. **Oracle Context**：依 `expected` 順序、每條的所有 Chunk 依 chunk_index 送入，跳過門檻、Reranker 與 Top-K 截斷；參考資料預算（6000 字）照正式流程套用，捨去段數記在紀錄中（登記時試算 54 題皆未超過預算）
6. **評估提問**一律記為 `source = eval`，`rag:stats` 預設排除
7. **confusable 類（Q30～Q39，含 Q30～Q38 雙胞胎題）**：key_points 在兩部法規間相同，正確性無法反映法規混淆。此類報告以 wrong_law 引用與文件層級正確率為主要指標，正確性只作參考
8. **Judge 自我一致性**：holdout 的 Judge 以同一個定版 Prompt 跑兩次，回報 Claim 標籤前後不一致的數量與清單。驗收（第 4 節）以第一次的結果計算；第二次只用來衡量自我一致性，不得據以調整 Prompt
9. **Judge 推理設定整章固定**：`gpt-5.4-2026-03-05`、temperature 0、推理維持預設（不推理），不得在調整 Prompt 時改動

