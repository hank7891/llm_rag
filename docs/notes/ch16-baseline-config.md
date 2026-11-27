# Ch16 設定快照（產生任何回答之前）

- 記錄時間：2026-11-24，分支 `ch16-full-eval`（自 `ch15-done` = `a0990da`）
- 取得方式：容器內讀取 `config()` 實際值（`.env` → `config/*.php`），Ollama `/api/tags`，`llama-server --version`

## 測試集

| 項目 | 值 |
| --- | --- |
| 測試集 | `tests/rag-set/v2.1-election/`（Ch15 凍結版），最後修改 commit `96bd4f1`（2026-11-23 22:15） |
| Ch16 轉換檔 | `tests/rag-set/ch16/testset.jsonl`（`build_testset.py` 產生：欄位轉換＋key_points／grading_notes），與預先登記同一個 commit |
| v2.1 全部 131 題 | yes 109、partial 8、no 14 |
| **單題 Q01～Q60** | **yes 50、partial 4（Q50、Q54、Q55、Q58）、no 6（Q49、Q51、Q52、Q53、Q56、Q57）** |
| 多輪 Q61～Q83（S01～S06，23 輪） | yes 21、partial 2（Q80、Q81） |
| Oracle 組（G3／G4）題數 | yes＋partial = 54 |

Q58 在 v2 是 no，v2.1 改為 partial（期望 公職法 §59-1、總統法 §55-1）。

## 檢索與門檻

| 項目 | 值 |
| --- | --- |
| Embedding | bge-m3（Ollama digest `7907646426070047a77226ac3e684fbbe8410524f7b4a74d02837e43f2146bab`，F16），Collection `company_docs_bge_m3` |
| 模式 | hybrid（RRF k=60）、keyword_only_policy = exact_only、dense／keyword 候選各 20 |
| Reranker | 開啟；bge-reranker-v2-m3 Q8_0（`~/models/bge-reranker-v2-m3-Q8_0.gguf`，635,676,416 bytes，sha256 前 16 碼 `a43c7c9b11a4c151`），llama.cpp `llama-server` 1.0.0（build 12359, b1b770d90），候選 20、keep_exact on、prefix_metadata on、min_score 不啟用、逾時 6 秒 |
| Top-K | retrieval.top_k 5、answer.top_k 5 |
| 門檻 T15 | **bge-m3 0.55**（`config/rag.php`；依 v2.1 Q01～Q60 校準，Q58 以 partial 計，見 `ch15-eval-q60.md`） |
| 切段 | `structure_v3:max600:ov15`（580 段，全部同一版本） |
| 參考資料預算 | context_budget_chars 6000（超過時從排名最後整段捨去） |
| 已索引文件 | 選舉法規 7 部（01～07）＋第一階段人資文件 8 份 |

## 回答與改寫

| 項目 | 值 |
| --- | --- |
| System Prompt | `resources/prompts/rag-answer.md`（sha256 `e442e93dc0a5c4b49289bde644588f8c82210f0b1aebac0099f606ac6a480839`） |
| Ollama | 0.40.13；**qwen3:8b**（digest `500a1f067a9f782620b40bee6f7b0c89e17ae61f686b92c24933e4ca4b2b8b41`，Q4_K_M），think **false**，num_ctx 8192，逾時 120 秒 |
| OpenAI | 設定值 **gpt-4.1-mini**（API 回應的實際快照記錄在每筆回答的 `model`），max_tokens 1024，逾時 60 秒 |
| 回答的 temperature | **未設定**：qwen3:8b 用 Modelfile 預設 0.6；OpenAI 用 API 預設 1。同一題重跑結論可能不同，所以 G1／G2 各跑 a、b 兩輪 |
| Query Rewriting | 開啟，provider = follow，Prompt v3（`rag-rewrite-v3.md` sha256 `3b45be261f88c41cd541e048d2d77944789148d63662b1754878ba0bed377773`）；ollama：think true、repeat_penalty 1.05、逾時 120 秒；openai：逾時 15 秒；temperature 0 |
| 對話 | window_turns 5、history_budget_chars 1500 |

## Judge（整章固定）

| 項目 | 值 |
| --- | --- |
| 模型 | OpenAI `gpt-5.4-2026-03-05`（帶日期快照） |
| temperature | 0 |
| 推理 | 維持預設（不推理）；整章固定，調整 Prompt 時不得改動 |
| 輸出 | strict JSON Schema 結構化輸出（登記前實測可用） |
| 選定理由 | 支援 strict JSON Schema 與 temperature 0 的最新帶日期快照；gpt-5.5 不支援 temperature 0，gpt-6.x 沒有帶日期快照。預估全量（含 b 輪與校準重跑）約 $19 |

## 紀錄（本章新增）

- `rag_query_log_contexts`：每個 `[n]` 一列，存實際送進 Prompt 的文字（`ReferenceContextBuilder` 組裝後、標籤中和後的版本）
- `rag_query_logs.context_source_key`（retrieval／oracle）、`dropped_chunk_count`
- 評估提問一律 `source_key = eval`；`rag:stats` 預設排除
