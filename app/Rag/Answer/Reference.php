<?php

namespace App\Rag\Answer;

/**
 * 編號對照表的一列：LLM 回答中的 [number] 對應哪一段 Chunk。只留在程式端，不送給 LLM。
 * text 是實際送進 Prompt 的文字（[number] 之後的部分），寫入 rag_query_log_contexts 供評估使用。
 */
final readonly class Reference
{
    public function __construct(
        public int $number,
        public int $chunkId,
        public int $documentId,
        public string $documentName,
        public ?string $section,
        public int $pageStart,
        public int $pageEnd,
        public float $score,
        public string $text = '',
    ) {}
}
