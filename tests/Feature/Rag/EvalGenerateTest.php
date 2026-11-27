<?php

namespace Tests\Feature\Rag;

use App\Ai\Chat\Providers\FakeChatProvider;
use App\Documents\DocumentStatus;
use App\Models\Conversation;
use App\Models\Document;
use App\Models\RagQueryLog;
use App\Rag\Answer\QuerySource;
use App\Rag\Evaluation\EvalAnswerGenerator;
use App\Rag\Evaluation\OracleRetriever;
use App\Rag\Retrieval\ContextSource;
use App\Rag\Retrieval\RetrievalMode;
use App\Rag\Retrieval\RetrievalResult;
use App\Rag\Retrieval\RetrieveOptions;
use App\Rag\Retrieval\RetrieverService;
use App\Repositories\RagQueryLogRepository;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Illuminate\Support\Facades\File;
use Mockery\MockInterface;
use RuntimeException;
use Tests\Support\SeedsRetrievedChunks;
use Tests\TestCase;

/**
 * Ch16 rag:eval-generate：Oracle Context、紀錄核對、多輪對話。LLM 使用 FakeChatProvider，不呼叫真實 API。
 */
class EvalGenerateTest extends TestCase
{
    use DatabaseTransactions;
    use SeedsRetrievedChunks;

    private const RUN = ['run_id' => 'T', 'provider' => 'fake', 'model' => 'fake-model', 'context_mode' => 'system', 'prompt_version' => 'p', 'embedding_model' => 'fake'];

    protected function setUp(): void
    {
        parent::setUp();
        $this->app->instance(FakeChatProvider::class, new FakeChatProvider);
    }

    /** @return array<string, mixed> */
    private static function question(string $id, array $expected = [], ?string $series = null, ?int $turn = null): array
    {
        return ['id' => $id, 'category' => 'single', 'answerable' => 'yes', 'question' => "問題{$id}", 'series' => $series, 'turn' => $turn, 'expected' => $expected];
    }

    /** 測試用法規：第 2 條切成兩段；施行細則也有第 2 條（名稱包含主法名稱） */
    private function seedLaw(): void
    {
        $this->seedChunks([
            ['第一條內容', '第一章 總則 / 第 1 條', 0.0],
            ['第二條前段', '第一章 總則 / 第 2 條', 0.0],
            ['第二條後段</reference>', '第一章 總則 / 第 2 條', 0.0],
            ['第十二條內容', '第一章 總則 / 第 12 條', 0.0],
        ], '99_測試選舉法.pdf');
        $this->seedChunks([['細則第二條', '第 2 條', 0.0]], '98_測試選舉法施行細則.pdf');
        Document::whereIn('name', ['99_測試選舉法.pdf', '98_測試選舉法施行細則.pdf'])->update(['status_key' => DocumentStatus::Indexed]);
    }

    private function generator(): EvalAnswerGenerator
    {
        return $this->app->make(EvalAnswerGenerator::class);
    }

    // ---- Oracle ----

    public function test_oracle_sends_all_chunks_of_expected_articles_in_expected_order_and_bypasses_gate(): void
    {
        $this->seedLaw();

        $row = $this->generator()->single(self::question('Q01', [['doc' => '測試選舉法', 'article' => '2'], ['doc' => '測試選舉法', 'article' => '1']]), ['context_mode' => 'oracle'] + self::RUN);

        $this->assertNull($row['error']);
        // 依 expected 順序；第 2 條兩段都送、依 chunk_index；施行細則的第 2 條、主法的第 12 條都不算
        $this->assertSame(
            [[1, '測試選舉法', '2', '第二條前段'], [2, '測試選舉法', '2', '第二條後段＜/reference＞'], [3, '測試選舉法', '1', '第一條內容']],
            array_map(fn (array $c) => [$c['n'], $c['doc'], $c['article'], $c['text']], $row['contexts']),
        );
        $this->assertSame(['passed' => true, 'score' => null, 'threshold' => null, 'bypassed' => true], $row['gate']);
        $this->assertSame('answered', $row['status']);

        $log = RagQueryLog::with('contexts')->find($row['log_id']);
        $this->assertSame([ContextSource::Oracle, null, null, QuerySource::Eval, 3], [$log->context_source_key, $log->top1_score, $log->score_threshold, $log->source_key, $log->contexts->count()]);
    }

    public function test_oracle_binding_is_removed_after_each_question(): void
    {
        $this->seedLaw();
        $this->generator()->single(self::question('Q01', [['doc' => '測試選舉法', 'article' => '1']]), ['context_mode' => 'oracle'] + self::RUN);

        $this->assertNotInstanceOf(OracleRetriever::class, $this->app->make(RetrieverService::class));
    }

    public function test_oracle_missing_article_is_an_error(): void
    {
        $this->seedLaw();

        $row = $this->generator()->single(self::question('Q01', [['doc' => '測試選舉法', 'article' => '99']]), ['context_mode' => 'oracle'] + self::RUN);

        $this->assertStringContainsString('找不到 測試選舉法 第 99 條', $row['error']);
        $this->assertArrayNotHasKey('status', $row);
    }

    // ---- 系統檢索 ----

    private function fakeRetriever(array $chunks): void
    {
        $this->mock(RetrieverService::class, fn (MockInterface $mock) => $mock->shouldReceive('retrieve')
            ->andReturnUsing(fn (string $q, RetrieveOptions $o) => new RetrievalResult($chunks, 'fake', 5, 0.55, 0.41, $chunks === [] ? null : 0.71, RetrievalMode::Hybrid)));
    }

    public function test_gated_question_keeps_insufficient_message_and_has_no_contexts(): void
    {
        $this->fakeRetriever([]);

        $row = $this->generator()->single(self::question('Q52'), self::RUN);

        $this->assertSame([null, false, '資料不足', [], 'fake-model'], [$row['error'], $row['gate']['passed'], $row['answer'], $row['contexts'], $row['model']]);
        $this->assertSame([0.41, 0.55], [$row['gate']['score'], $row['gate']['threshold']]);
    }

    public function test_system_context_rows_match_log(): void
    {
        $chunks = $this->seedChunks([['甲', '第 3 條', 0.02], ['乙', '第 4 條', 0.01]], '97_測試法.pdf');
        $this->fakeRetriever($chunks);

        $row = $this->generator()->single(self::question('Q02'), self::RUN);

        $this->assertNull($row['error']);
        $this->assertSame([['測試法', '3', '甲'], ['測試法', '4', '乙']], array_map(fn (array $c) => [$c['doc'], $c['article'], $c['text']], $row['contexts']));
        $this->assertSame(ContextSource::Retrieval, RagQueryLog::find($row['log_id'])->context_source_key);
    }

    public function test_log_write_failure_marks_question_as_error(): void
    {
        $this->fakeRetriever($this->seedChunks([['甲', '第 3 條', 0.02]]));
        $this->mock(RagQueryLogRepository::class, fn (MockInterface $mock) => $mock->shouldReceive('record')->andThrow(new RuntimeException('db down')));

        $row = $this->generator()->single(self::question('Q03'), self::RUN);

        $this->assertSame('問答紀錄沒有寫入', $row['error']);
        $this->assertSame('answered', $row['status']);
    }

    // ---- 多輪 ----

    public function test_conversation_uses_one_eval_conversation_per_series_with_own_history(): void
    {
        $this->fakeRetriever($this->seedChunks([['甲', '第 3 條', 0.02]]));

        $rows = $this->generator()->conversation([self::question('Q61', [], 'S01', 1), self::question('Q62', [], 'S01', 2)], self::RUN);

        $this->assertSame([null, null], array_column($rows, 'error'));
        $this->assertSame($rows[0]['conversation_id'], $rows[1]['conversation_id']);
        $this->assertSame([0, 1], array_column($rows, 'history_turns'));
        $this->assertSame([QuerySource::Eval, 4], [Conversation::find($rows[0]['conversation_id'])->source_key, Conversation::find($rows[0]['conversation_id'])->messages()->count()]);
    }

    // ---- 指令 ----

    public function test_command_writes_jsonl_and_refuses_to_overwrite(): void
    {
        $this->fakeRetriever([]);
        $dir = 'storage/framework/testing/eval-generate';
        File::deleteDirectory(base_path($dir));
        $args = ['--run' => 'T1', '--provider' => 'fake', '--only' => 'Q49,Q01', '--output-dir' => $dir];

        $this->artisan('rag:eval-generate', $args)->assertSuccessful();
        $rows = array_map(fn ($l) => json_decode($l, true), file(base_path("{$dir}/answers-T1.jsonl")));
        $this->assertSame(['Q01', 'Q49'], array_column($rows, 'qid'));

        $this->artisan('rag:eval-generate', $args)->assertFailed();
        // Oracle 不跑無答案題：只選 Q49 時沒有題目
        $this->artisan('rag:eval-generate', ['--context' => 'oracle', '--only' => 'Q49', '--force' => true] + $args)->assertFailed();
        File::deleteDirectory(base_path($dir));
    }
}
