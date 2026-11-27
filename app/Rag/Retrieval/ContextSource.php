<?php

namespace App\Rag\Retrieval;

/**
 * Context 的來源（rag_query_logs.context_source_key）。oracle 只用於評估（Ch16）：以測試集指定的條文取代檢索結果。
 */
enum ContextSource: string
{
    case Retrieval = 'retrieval';
    case Oracle = 'oracle';
}
