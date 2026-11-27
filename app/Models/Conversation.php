<?php

namespace App\Models;

use App\Rag\Answer\QuerySource;
use Illuminate\Database\Eloquent\Model;
use Illuminate\Database\Eloquent\Relations\HasMany;

/**
 * @property int $id
 * @property string|null $provider 建立對話時的回答 Provider（Ch14 起記錄；Ch13 建立的對話為 null）
 * @property QuerySource|null $source_key 建立來源（Ch16 起記錄）；eval 為評估建立的對話，日後的對話清單必須排除
 */
class Conversation extends Model
{
    protected $fillable = ['provider', 'source_key'];

    protected $casts = ['source_key' => QuerySource::class];

    public function messages(): HasMany
    {
        return $this->hasMany(ConversationMessage::class);
    }
}
