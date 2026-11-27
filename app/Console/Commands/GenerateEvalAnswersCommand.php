<?php

namespace App\Console\Commands;

use App\Ai\Embedding\EmbeddingService;
use App\Rag\Evaluation\EvalAnswerGenerator;
use Illuminate\Console\Command;
use Illuminate\Support\Facades\File;

/**
 * Ch16：以正式問答流程逐題產生回答，寫入 storage/eval/ch16/answers-{run}.jsonl（一題一行，交給 rag:eval-judge 與人工標註）。
 * 單題只跑 Q01～Q60（turn 為 null）；Oracle 只跑 answerable 為 yes／partial；多輪每個系列開一段新對話。
 */
class GenerateEvalAnswersCommand extends Command
{
    protected $signature = 'rag:eval-generate
        {--run= : 組別與輪次，也是檔名（例如 G1a、G3、M1）}
        {--provider= : 回答 Provider（ollama／openai）}
        {--context=system : system（系統檢索）／oracle（測試集指定的條文）}
        {--multiturn : 多輪（Q61～Q83，依 series 開新對話）}
        {--set=tests/rag-set/ch16/testset.jsonl : 測試集}
        {--only= : 只跑這些題號或系列（逗號分隔，例如 Q01,Q40 或 S01），冒煙測試用}
        {--output-dir=storage/eval/ch16 : 輸出目錄}
        {--force : 輸出檔已存在時覆寫}';

    protected $description = 'Ch16：以 RagAnswerService 逐題產生回答（系統檢索／Oracle／多輪），逐題核對紀錄中的 Context';

    public function handle(EvalAnswerGenerator $generator, EmbeddingService $embedding): int
    {
        $runId = $this->option('run');
        $provider = $this->option('provider');
        $mode = $this->option('context');
        $multiturn = (bool) $this->option('multiturn');
        if ($runId === null || ! preg_match('/^[A-Za-z0-9_-]+$/', $runId) || $provider === null || ! in_array($mode, ['system', 'oracle'], true) || ($multiturn && $mode === 'oracle')) {
            $this->error('需要 --run（英數字）、--provider；--context 只能是 system 或 oracle，多輪只能用 system');

            return self::INVALID;
        }

        $path = base_path($this->option('output-dir'))."/answers-{$runId}.jsonl";
        if (File::exists($path) && ! $this->option('force')) {
            $this->error("{$path} 已存在；確定要重跑請加 --force");

            return self::FAILURE;
        }

        $questions = $this->select($mode, $multiturn);
        if ($questions === []) {
            $this->error('沒有符合條件的題目');

            return self::FAILURE;
        }

        $promptPath = config('rag.answer.system_prompt');
        $run = [
            'run_id' => $runId,
            'provider' => $provider,
            'model' => config("llm.{$provider}.model"),
            'context_mode' => $mode,
            'prompt_version' => basename($promptPath).'@'.substr(hash_file('sha256', $promptPath), 0, 8),
            'embedding_model' => $embedding->defaultModel(),
        ];

        File::ensureDirectoryExists(dirname($path));
        $file = fopen($path, 'w');
        $rows = [];
        $write = function (array $row) use ($file, &$rows) {
            // 逐題寫入：中途中斷時已完成的題目仍保留
            fwrite($file, json_encode($row, JSON_UNESCAPED_UNICODE)."\n");
            fflush($file);
            $rows[] = $row;
            $this->line(sprintf('%s %s %s %s', $row['qid'], $row['status'] ?? 'error', $row['latency_ms'].'ms', $row['error'] ?? ''));
        };

        if ($multiturn) {
            foreach (collect($questions)->groupBy('series') as $turns) {
                array_map($write, $generator->conversation($turns->sortBy('turn')->values()->all(), $run));
            }
        } else {
            foreach ($questions as $q) {
                $write($generator->single($q, $run));
            }
        }
        fclose($file);

        $this->newLine();
        $this->table(['項目', '結果'], $this->summary($rows));
        $errors = array_filter($rows, fn (array $r) => $r['error'] !== null);
        if ($errors !== []) {
            $this->error('錯誤 '.count($errors).' 題：');
            foreach ($errors as $r) {
                $this->line("  {$r['qid']}：{$r['error']}");
            }
        }
        $this->line("結果已寫入 {$path}");

        return $errors === [] ? self::SUCCESS : self::FAILURE;
    }

    /** @return list<array<string, mixed>> */
    private function select(string $mode, bool $multiturn): array
    {
        $only = $this->option('only') === null ? null : array_map('trim', explode(',', $this->option('only')));
        $lines = array_filter(explode("\n", File::get(base_path($this->option('set')))));

        return array_values(array_filter(
            array_map(fn (string $l) => json_decode($l, true), $lines),
            fn (array $q) => ($multiturn ? $q['turn'] !== null : $q['turn'] === null)
                && ($mode !== 'oracle' || $q['answerable'] !== 'no')
                && ($only === null || in_array($q['id'], $only, true) || in_array($q['series'], $only, true)),
        ));
    }

    /**
     * @param  list<array<string, mixed>>  $rows
     * @return list<array{string, string}>
     */
    private function summary(array $rows): array
    {
        $ok = array_filter($rows, fn (array $r) => isset($r['status']));
        $called = array_filter($ok, fn (array $r) => $r['llm_called']);
        $latencies = array_map(fn (array $r) => $r['latency_ms'], $ok);
        sort($latencies);
        $p95 = $latencies === [] ? '—' : $latencies[(int) ceil(count($latencies) * 0.95) - 1];
        $degraded = fn (string $prefix) => count(array_filter($ok, fn (array $r) => collect($r['degraded'])->contains(fn ($d) => str_starts_with($d, $prefix))));
        $blocked = array_filter($ok, fn (array $r) => ! $r['gate']['passed']);

        return [
            ['題數（完成／全部）', count($ok).' / '.count($rows)],
            ['門檻擋下（未呼叫 LLM）', count($blocked).($blocked === [] ? '' : '：'.implode('、', array_column($blocked, 'qid')))],
            ['呼叫 LLM', (string) count($called)],
            ['LLM 回答資料不足', (string) count(array_filter($called, fn (array $r) => $r['status'] === 'insufficient_by_llm'))],
            ['輸出被截斷（finish_reason = length）', (string) count(array_filter($called, fn (array $r) => $r['finish_reason'] === 'length'))],
            ['參考資料超過預算被捨去的題數', (string) count(array_filter($ok, fn (array $r) => $r['dropped_chunk_count'] > 0))],
            ['latency 平均／p95（ms，全部完成的題目）', ($latencies === [] ? '—' : (int) round(array_sum($latencies) / count($latencies)))." / {$p95}"],
            ['Reranker 降級', (string) $degraded('rerank')],
            ['改寫 fallback', (string) $degraded('rewrite_fallback')],
            ['錯誤（含紀錄核對失敗）', (string) count(array_filter($rows, fn (array $r) => $r['error'] !== null))],
        ];
    }
}
