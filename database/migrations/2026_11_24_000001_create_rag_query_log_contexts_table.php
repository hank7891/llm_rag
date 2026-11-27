<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

return new class extends Migration
{
    public function up(): void
    {
        if (! Schema::hasTable('rag_query_log_contexts')) {
            Schema::create('rag_query_log_contexts', function (Blueprint $table) {
                $table->id();
                $table->unsignedBigInteger('rag_query_log_id')->comment('關聯問答紀錄(rag_query_logs)');
                $table->unsignedSmallInteger('number')->comment('參考資料編號，即 Prompt 與回答中的 [n]');
                // 不設 Foreign Key：重新切段會刪除舊 Chunk，紀錄要保留當下的內容
                $table->unsignedBigInteger('chunk_id')->comment('關聯 Chunk 資料(document_chunks)；重新切段後可能已不存在');
                $table->string('document_name')->comment('當下的文件名稱');
                $table->string('section', 500)->nullable()->comment('當下的章節／條號');
                $table->unsignedInteger('page_start')->comment('起始頁碼');
                $table->unsignedInteger('page_end')->comment('結束頁碼');
                $table->mediumText('content')->comment('實際送進 Prompt 的文字（[n] 之後的部分，已經過標籤中和）');
                $table->timestamp('created_at')->nullable();

                $table->unique(['rag_query_log_id', 'number']);
                $table->foreign('rag_query_log_id')->references('id')->on('rag_query_logs')->cascadeOnDelete();
            });
        }

        Schema::table('rag_query_logs', function (Blueprint $table) {
            if (! Schema::hasColumn('rag_query_logs', 'context_source_key')) {
                $table->string('context_source_key', 20)->default('retrieval')->after('passed_count')->comment('Context 來源(enum-ContextSource)：retrieval 正式檢索、oracle 評估用標準條文');
            }
            if (! Schema::hasColumn('rag_query_logs', 'dropped_chunk_count')) {
                $table->unsignedSmallInteger('dropped_chunk_count')->default(0)->after('context_source_key')->comment('超過 context_budget_chars 而捨去的 Chunk 數');
            }
        });
    }

    public function down(): void
    {
        Schema::dropIfExists('rag_query_log_contexts');

        Schema::table('rag_query_logs', function (Blueprint $table) {
            foreach (['context_source_key', 'dropped_chunk_count'] as $column) {
                if (Schema::hasColumn('rag_query_logs', $column)) {
                    $table->dropColumn($column);
                }
            }
        });
    }
};
