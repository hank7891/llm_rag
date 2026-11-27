<?php

namespace App\Repositories;

use App\Models\RagQueryLog;
use App\Rag\Answer\QuerySource;
use App\Rag\Answer\RagAnswer;
use App\Rag\Answer\Reference;
use Carbon\CarbonInterface;
use Illuminate\Support\Facades\DB;

class RagQueryLogRepository
{
    /**
     * 統計用（rag:stats）：指定期間的問答紀錄，可排除評估（eval）的提問。
     *
     * @param  list<QuerySource>  $excludeSources
     * @return list<RagQueryLog>
     */
    public function between(?CarbonInterface $since, ?CarbonInterface $until, array $excludeSources = []): array
    {
        return RagQueryLog::query()
            ->when($since, fn ($q) => $q->where('created_at', '>=', $since))
            ->when($until, fn ($q) => $q->where('created_at', '<', $until))
            ->when($excludeSources !== [], fn ($q) => $q->whereNotIn('source_key', array_map(fn (QuerySource $s) => $s->value, $excludeSources)))
            ->orderBy('id')
            ->get()
            ->all();
    }

    /**
     * 問答紀錄與實際送進 Prompt 的參考資料（rag_query_log_contexts）在同一個 Transaction 寫入，不會只留下一半。
     */
    public function record(string $question, RagAnswer $answer, QuerySource $source): RagQueryLog
    {
        return DB::transaction(function () use ($question, $answer, $source) {
            $log = $this->create($question, $answer, $source);
            $log->contexts()->createMany(array_map(fn (Reference $r) => [
                'number' => $r->number,
                'chunk_id' => $r->chunkId,
                'document_name' => $r->documentName,
                'section' => $r->section,
                'page_start' => $r->pageStart,
                'page_end' => $r->pageEnd,
                'content' => $r->text,
                'created_at' => $log->created_at,
            ], $answer->references));

            return $log;
        });
    }

    /** 評估用：以 id 讀回紀錄與 contexts，核對實際寫入的內容 */
    public function findWithContexts(int $id): ?RagQueryLog
    {
        return RagQueryLog::with('contexts')->find($id);
    }

    private function create(string $question, RagAnswer $answer, QuerySource $source): RagQueryLog
    {
        return RagQueryLog::create([
            'conversation_id' => $answer->conversationId,
            'question' => $question,
            'rewritten_question' => $answer->rewrite?->question,
            'rewrite_status_key' => $answer->rewrite?->status,
            'rewrite_ms' => $answer->rewrite?->latencyMs,
            'top1_score' => $answer->retrieval->topScore(),
            'score_threshold' => $answer->retrieval->scoreThreshold,
            'passed_count' => count($answer->retrieval->chunks),
            'context_source_key' => $answer->retrieval->contextSource,
            'dropped_chunk_count' => $answer->droppedChunks,
            'status_key' => $answer->status,
            'source_key' => $source,
            'llm_called' => $answer->llmCalled,
            'citation_count' => count($answer->citations),
            'invalid_ref_count' => count($answer->invalidRefs),
            'uncited' => $answer->uncited,
            'embedding_model' => $answer->retrieval->model,
            'provider' => $answer->provider,
            'model' => $answer->model,
            'input_tokens' => $answer->usage?->inputTokens,
            'output_tokens' => $answer->usage?->outputTokens,
            'retrieval_ms' => $answer->retrievalMs,
            'reranked' => $answer->retrieval->reranked,
            'rerank_degraded' => $answer->retrieval->rerankDegraded,
            'rerank_ms' => $answer->retrieval->rerankMs,
            'llm_ms' => $answer->llmMs,
            'created_at' => now(),
        ]);
    }
}
