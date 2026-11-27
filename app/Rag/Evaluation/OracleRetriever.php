<?php

namespace App\Rag\Evaluation;

use App\Models\DocumentChunk;
use App\Rag\Retrieval\ContextSource;
use App\Rag\Retrieval\RetrievalResult;
use App\Rag\Retrieval\RetrievedChunk;
use App\Rag\Retrieval\RetrieveOptions;
use App\Rag\Retrieval\RetrieverService;
use App\Repositories\DocumentChunkRepository;
use RuntimeException;

/**
 * Ch16 Oracle Context：以測試集指定的條文取代檢索結果，只在 rag:eval-generate --context=oracle 綁定。
 *
 * 不是包住 RetrieverService 的 Decorator，而是整個取代 retrieve()：不呼叫父類別的建構子與檢索，
 * 所以門檻、Reranker、Top-K 截斷都不會發生（RetrieveOptions 一律忽略）。依 expected 的順序、每條的所有 Chunk 依 chunk_index 送入。
 * 參考資料預算仍由 RagAnswerService 照正式流程套用。
 */
class OracleRetriever extends RetrieverService
{
    /** @param list<array{doc: string, article: string}> $expected */
    public function __construct(
        private readonly DocumentChunkRepository $repository,
        private readonly array $expected,
        private readonly string $embeddingModel,
    ) {}

    public function retrieve(string $query, RetrieveOptions $options = new RetrieveOptions): RetrievalResult
    {
        $chunks = [];
        foreach ($this->expected as $e) {
            $rows = $this->repository->indexedArticle($e['doc'], $e['article']);
            if ($rows->isEmpty()) {
                throw new RuntimeException("Oracle：找不到 {$e['doc']} 第 {$e['article']} 條的 Chunk");
            }

            // score 型別不可為 null，填 0.0 佔位；排序與捨去都不讀這個值。Rank 欄位都是 null（沒有經過任何排序階段）
            array_push($chunks, ...$rows->map(fn (DocumentChunk $c) => new RetrievedChunk(
                $c->id, $c->document_id, $c->document->name, $c->section, $c->page_start, $c->page_end, $c->content, 0.0,
            ))->all());
        }

        // 門檻、Dense 最高分都是 null：紀錄的 top1_score、score_threshold 為 NULL，context_source_key = oracle
        return new RetrievalResult($chunks, $this->embeddingModel, count($chunks), null, contextSource: ContextSource::Oracle);
    }
}
