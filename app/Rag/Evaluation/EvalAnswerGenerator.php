<?php

namespace App\Rag\Evaluation;

use App\Models\RagQueryLog;
use App\Models\RagQueryLogContext;
use App\Rag\Answer\AnswerOptions;
use App\Rag\Answer\QuerySource;
use App\Rag\Answer\RagAnswer;
use App\Rag\Answer\RagAnswerService;
use App\Rag\Answer\Reference;
use App\Rag\Citation\Citation;
use App\Rag\Conversation\RewriteStatus;
use App\Rag\Retrieval\ContextSource;
use App\Rag\Retrieval\RetrieverService;
use App\Repositories\ConversationRepository;
use App\Repositories\DocumentChunkRepository;
use App\Repositories\RagQueryLogRepository;
use Illuminate\Contracts\Container\Container;
use Illuminate\Support\Str;
use Throwable;

/**
 * Ch16 rag:eval-generate：以正式問答流程（RagAnswerService）逐題產生回答，輸出 answers-*.jsonl 的一行。
 *
 * Oracle 只替換「取得 Context」：每題綁定一個 OracleRetriever 後才建立 RagAnswerService（bind，每次重新建立），其餘流程相同。
 * 每題核對 rag_query_log_contexts：列數等於送出的 [n] 數、串起來與 Prompt 中的參考資料逐字相同；不符或紀錄寫入失敗時該題標為錯誤。
 */
class EvalAnswerGenerator
{
    private ?int $lastLogId = null;

    public function __construct(
        private readonly Container $app,
        private readonly DocumentChunkRepository $chunks,
        private readonly ConversationRepository $conversations,
        private readonly RagQueryLogRepository $logs,
    ) {
        // RagAnswerService 寫紀錄失敗只留 warning，不回傳 id；評估需要逐題核對，所以從 Model 事件取得
        RagQueryLog::created(function (RagQueryLog $log) {
            $this->lastLogId = $log->id;
        });
    }

    /**
     * @param  array<string, mixed>  $question  testset.jsonl 的一題
     * @param  array<string, mixed>  $run  run_id、provider、model、context_mode、prompt_version、embedding_model
     * @return array<string, mixed>
     */
    public function single(array $question, array $run): array
    {
        $oracle = $run['context_mode'] === 'oracle';
        if ($oracle) {
            $this->app->instance(RetrieverService::class, new OracleRetriever($this->chunks, $question['expected'], $run['embedding_model']));
        }

        try {
            return $this->ask($question, $run, null);
        } finally {
            if ($oracle) {
                $this->app->forgetInstance(RetrieverService::class);
            }
        }
    }

    /**
     * 同一個系列開一段新對話（標記為 eval），依 turn 順序走真實的對話路徑：歷史是這個模型自己的回答。
     *
     * @param  list<array<string, mixed>>  $turns
     * @param  array<string, mixed>  $run
     * @return list<array<string, mixed>>
     */
    public function conversation(array $turns, array $run): array
    {
        $conversationId = $this->conversations->create($run['provider'], QuerySource::Eval)->id;

        return array_map(fn (array $q) => $this->ask($q, $run, $conversationId), $turns);
    }

    /**
     * @param  array<string, mixed>  $q
     * @param  array<string, mixed>  $run
     * @return array<string, mixed>
     */
    private function ask(array $q, array $run, ?int $conversationId): array
    {
        $base = [
            'run_id' => $run['run_id'], 'qid' => $q['id'], 'series' => $q['series'], 'turn' => $q['turn'],
            'category' => $q['category'], 'answerable' => $q['answerable'], 'question' => $q['question'],
            'provider' => $run['provider'], 'model' => $run['model'], 'context_mode' => $run['context_mode'],
            'prompt_version' => $run['prompt_version'], 'conversation_id' => $conversationId,
        ];

        $this->lastLogId = null;
        $startedAt = hrtime(true);
        try {
            $answer = $this->app->make(RagAnswerService::class)
                ->answer($q['question'], new AnswerOptions($run['provider'], QuerySource::Eval, $conversationId));
        } catch (Throwable $e) {
            return $base + ['latency_ms' => $this->elapsedMs($startedAt), 'error' => $e::class.': '.$e->getMessage()];
        }
        $latency = $this->elapsedMs($startedAt);

        $expectedSource = $run['context_mode'] === 'oracle' ? ContextSource::Oracle : ContextSource::Retrieval;

        return array_merge($base, $this->fields($answer, $latency), [
            // 有呼叫 LLM 時以 API 回應的實際模型取代設定值
            'model' => $answer->model ?? $run['model'],
            'log_id' => $this->lastLogId,
            'error' => $this->verifyLog($answer, $expectedSource),
        ]);
    }

    /** @return array<string, mixed> */
    private function fields(RagAnswer $a, int $latency): array
    {
        $r = $a->retrieval;
        $oracle = $r->contextSource === ContextSource::Oracle;

        return [
            'rewritten_query' => $a->rewrite?->question,
            'rewrite_status' => $a->rewrite?->status->value,
            'history_turns' => $a->historyTurns,
            'gate' => $oracle
                ? ['passed' => true, 'score' => null, 'threshold' => null, 'bypassed' => true]
                : ['passed' => $r->hasCandidates(), 'score' => $r->topScore(), 'threshold' => $r->scoreThreshold, 'exact_hit_count' => $r->exactHitCount],
            'contexts' => array_map(fn (Reference $ref) => [
                'n' => $ref->number, 'chunk_id' => $ref->chunkId, 'doc' => self::docName($ref->documentName),
                'article' => self::article($ref->section), 'section' => $ref->section, 'text' => $ref->text,
            ], $a->references),
            'dropped_chunk_count' => $a->droppedChunks,
            'answer' => $a->answer,
            'raw_answer' => $a->rawAnswer,
            'status' => $a->status->value,
            'llm_called' => $a->llmCalled,
            'finish_reason' => $a->finishReason?->value,
            'citations' => array_map(fn (Citation $c) => [
                'n' => $c->ref, 'doc' => self::docName($c->documentName), 'article' => self::article($c->section), 'page' => $c->pageStart,
            ], $a->citations),
            'invalid_ref_count' => count($a->invalidRefs),
            'latency_ms' => $latency,
            'timing' => ['rewrite_ms' => $a->rewrite?->latencyMs, 'retrieval_ms' => $a->retrievalMs, 'llm_ms' => $a->llmMs, 'rerank_ms' => $r->rerankMs],
            'tokens' => $a->usage === null ? (object) [] : ['input' => $a->usage->inputTokens, 'output' => $a->usage->outputTokens],
            'rewrite_tokens' => $a->rewrite?->usage === null ? null : ['input' => $a->rewrite->usage->inputTokens, 'output' => $a->rewrite->usage->outputTokens],
            'degraded' => array_values(array_filter([
                $r->rerankDegraded ? 'rerank' : null,
                $a->rewrite?->status === RewriteStatus::Fallback ? 'rewrite_fallback:'.$a->rewrite->failureReason : null,
            ])),
        ];
    }

    /**
     * 紀錄必須完整：有寫入、來源標記正確、contexts 列數等於送出的 [n] 數，且串起來與 Prompt 中 <reference> 內的文字逐字相同。
     */
    private function verifyLog(RagAnswer $answer, ContextSource $expectedSource): ?string
    {
        if ($this->lastLogId === null) {
            return '問答紀錄沒有寫入';
        }

        $log = $this->logs->findWithContexts($this->lastLogId);
        if ($log === null) {
            return "問答紀錄 {$this->lastLogId} 寫入失敗（transaction 已還原）";
        }
        if ($log->context_source_key !== $expectedSource) {
            return "context_source_key 為 {$log->context_source_key->value}，應為 {$expectedSource->value}";
        }
        if ($log->contexts->count() !== count($answer->references)) {
            return "rag_query_log_contexts {$log->contexts->count()} 列，送出的 [n] 有 ".count($answer->references).' 個';
        }
        if ($answer->llmCalled) {
            $sent = Str::between($answer->messages[array_key_last($answer->messages)]->content, "<reference>\n", "\n</reference>");
            $logged = $log->contexts->map(fn (RagQueryLogContext $c) => "[{$c->number}] {$c->content}")->implode("\n");
            if ($sent !== $logged) {
                return 'rag_query_log_contexts 的文字與 Prompt 不同';
            }
        }

        return null;
    }

    /** 01_公職人員選舉罷免法.pdf → 公職人員選舉罷免法（與 testset.jsonl 的 expected[].doc 相同） */
    public static function docName(string $documentName): string
    {
        return preg_replace('/^\d+_|\.pdf$/u', '', $documentName);
    }

    /** 「第三章 … / 第 59-1 條」→ 59-1；沒有條號時為 null */
    public static function article(?string $section): ?string
    {
        return preg_match('/第\s*([0-9]+(?:-[0-9]+)?)\s*條$/u', Str::afterLast($section ?? '', ' / '), $m) ? $m[1] : null;
    }

    private function elapsedMs(int $startedAt): int
    {
        return intdiv(hrtime(true) - $startedAt, 1_000_000);
    }
}
