<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

return new class extends Migration
{
    public function up(): void
    {
        if (! Schema::hasColumn('conversations', 'source_key')) {
            Schema::table('conversations', function (Blueprint $table) {
                $table->string('source_key', 20)->nullable()->after('provider')->comment('建立來源(enum-QuerySource)：api／cli／eval；eval 為評估建立的對話，不可出現在對話清單。Ch16 之前建立的對話為 null');
            });
        }
    }

    public function down(): void
    {
        if (Schema::hasColumn('conversations', 'source_key')) {
            Schema::table('conversations', function (Blueprint $table) {
                $table->dropColumn('source_key');
            });
        }
    }
};
