<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Model;

/**
 * 問答當下實際送進 Prompt 的參考資料，一個 [n] 一列（Ch16：Judge 以此評估，不重新檢索）。
 *
 * @property int $id
 * @property int $rag_query_log_id
 * @property int $number
 * @property int $chunk_id
 * @property string $document_name
 * @property string|null $section
 * @property int $page_start
 * @property int $page_end
 * @property string $content
 */
class RagQueryLogContext extends Model
{
    public $timestamps = false;

    protected $fillable = ['rag_query_log_id', 'number', 'chunk_id', 'document_name', 'section', 'page_start', 'page_end', 'content', 'created_at'];

    protected function casts(): array
    {
        return [
            'rag_query_log_id' => 'integer',
            'number' => 'integer',
            'chunk_id' => 'integer',
            'page_start' => 'integer',
            'page_end' => 'integer',
        ];
    }
}
