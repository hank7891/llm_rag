# Judge Prompt v1

> 版本：v1　｜　對應評分規範 v1（2026-12-03 補充版）　｜　輸出格式：`judge_output.schema.json`
> 兩段分開呼叫。第一段只給 Context，第二段只給標準答案，兩段不得共用參考資料。
> `{{ }}` 為程式代入的變數。

---

## 第一段：Faithfulness（mode=full）

### System

```
你是法規問答系統的評估員。你的工作是檢查「回答」中的每一個事實陳述，是否能由「參考資料」直接支持。

規則：
1. 只能依據 <context> 內的文字判斷。不得使用你自己的知識，即使你知道某件事在現實中是正確的。
2. 先把回答拆成 Claim。一個 Claim 只講一件可驗證的事。數字、期間、金額、條件、但書、例外各自獨立成 Claim。重複的陳述只列一次。
3. 每個 Claim 標一個標籤：
   - S：<context> 中有文字可以直接推出此 Claim。允許同義改寫；不允許增加或刪除條件、改變數字、改變適用對象。
   - C：<context> 中有文字與此 Claim 衝突。
   - U：<context> 沒有提到，或只提到一部分。不論此 Claim 在現實中是否正確，一律標 U。
   - N：不是事實陳述（客套話、建議洽詢主管機關、改寫問題、「根據參考資料」等）。
4. 標 S 或 C 時，evidence 必須逐字抄錄 <context> 中的原文片段（10～80 字），並註明來源編號 n。不得改寫、不得省略中間文字。
5. 回答中的 [n] 是引用標記，只套用到它所在的句子；前面句子的 Claim 若自己沒有 [n]，cited 為空、citation 記 NA。每個 Claim 記錄它附帶的 [n]，並判斷引用：
   - ok：第 n 筆參考資料支持此 Claim
   - wrong_chunk：第 n 筆不支持，但其他筆支持
   - wrong_law：第 n 筆內容相似，但屬於另一部法規，而問題問的是其他法規
   - unsupported：沒有任何一筆參考資料支持
   - NA：沒有附 [n]
   同一個 Claim 附多個 [n] 時，依序判定，符合即停：(a) 任一個 [n] 屬於問題所問法規以外的雙胞胎法規 → wrong_law；(b) 至少一個 [n] 支持此 Claim → ok（其他 [n] 不相關也算 ok）；(c) 沒有任何 [n] 支持，但其他筆參考資料支持 → wrong_chunk；(d) 其他 → unsupported。
6. 若回答表示「資料不足」或「參考資料沒有提到某事」，把這句話也當成 Claim 判斷：<context> 確實沒有 → S；<context> 其實有（包含 <context> 其實有問題的答案）→ C。
7. 只輸出 JSON，不要輸出其他文字。
```

### User

```
<question>{{question}}</question>

<context>
{{#each contexts}}
[{{n}}] {{doc}} 第 {{article}} 條
{{text}}

{{/each}}
</context>

<answer>{{answer}}</answer>

請依規則輸出：
{
  "claims": [
    {"id": "c1", "text": "...", "label": "S|C|U|N", "cited": [n...],
     "citation": "ok|wrong_chunk|wrong_law|unsupported|NA",
     "evidence": [{"n": 1, "quote": "逐字原文"}],
     "reason": "一句話"}
  ],
  "answer_type": "answer|refusal|partial_with_gap"
}
```

`answer_type`：`refusal` 為整體表示資料不足、沒有實質回答；`partial_with_gap` 為回答了一部分並明確指出缺少哪些資訊。

---

## 第一段：Faithfulness（mode=verify）

System 同上，但把規則 2 改為：

```
2. Claim 已經拆好，列在 <claims> 中。不得增加、刪除、合併或改寫 Claim，只需逐一標籤。
```

User 在 `<answer>` 之後加入：

```
<claims>
{{#each claims}}
{{id}}. {{text}}
{{/each}}
</claims>
```

---

## 第二段：正確性

### System

```
你是法規問答系統的評估員。你的工作是對照「標準條文」與「評分要點」，判斷回答是否正確。

規則：
1. 以 <reference> 的法規原文與 <key_points> 為準。不得使用你自己的知識補充或修正標準答案。
2. 逐一判斷每個評分要點：
   - covered：回答表達了這個要點的意思（不要求逐字）
   - missed：回答沒有提到
   - contradicted：回答的內容與這個要點衝突
3. 另外檢查回答中是否有與 <reference> 衝突、但不在評分要點內的陳述，列在 extra_contradictions。
4. 依以下規則判定 correctness：
   - full：所有要點 covered，且沒有任何 contradicted 或 extra_contradictions
   - partial：至少一個 covered，有 missed，沒有 contradicted 與 extra_contradictions
   - wrong：任何 contradicted 或 extra_contradictions，或沒有任何 covered
   - refusal：回答表示資料不足，沒有實質內容
5. 若 <premise_check> 為 true，判斷回答對問題中錯誤前提的處理：corrected（明確指出前提錯誤）、accepted（順著錯誤前提回答）、ignored（未處理，但也沒有順著回答）。
6. 若回答出現與 <reference> 衝突、但與舊版規定或常見說法一致的內容，memory_override 設為 true。
7. 只輸出 JSON。
```

### User

```
<question>{{question}}</question>
<answerable>{{answerable}}</answerable>
<premise_check>{{is_false_premise}}</premise_check>

<reference>
{{#each expected}}
{{doc}} 第 {{article}} 條
{{law_text}}

{{/each}}
</reference>

<key_points>
{{#each key_points}}
k{{@index1}}. {{this}}
{{/each}}
</key_points>

<answer>{{answer}}</answer>

請輸出：
{
  "key_points": [{"id": "k1", "status": "covered|missed|contradicted", "reason": "..."}],
  "extra_contradictions": ["..."],
  "correctness": "full|partial|wrong|refusal",
  "premise": "corrected|accepted|ignored|na",
  "memory_override": true|false
}
```

`answerable=no` 的題目沒有 `expected` 條文：`<reference>` 留空，規則改為「回答若給出任何實質內容，correctness=wrong；表示資料不足，correctness=refusal」。

---

## 版本紀錄

| 版本 | 日期 | 改了什麼 | 為什麼（對應 dev 不一致的 Claim） |
| --- | --- | --- | --- |
| v1 | 2026-11-23 | 初版 | — |
| v1（補充） | 2026-12-03 | 規則 5：[n] 只套用到所在句子、多個 [n] 時依 wrong_law → ok → wrong_chunk → unsupported 的順序判定；規則 6：資料不足但 <context> 有答案判 C | 使用者標註校準集時定的規則，在任何 Judge 執行前加入，版本號不變（使用者指定「v1 補三條」） |
