package dev.utubot.phone.data

import android.content.Context
import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.stringPreferencesKey
import androidx.datastore.preferences.preferencesDataStore
import dev.utubot.phone.model.Ask
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.map
import kotlinx.serialization.builtins.ListSerializer
import kotlinx.serialization.json.Json

private val Context.asksStore: DataStore<Preferences> by preferencesDataStore(name = "utubot_phone_asks")

class AskStore(private val context: Context) {
    private val key = stringPreferencesKey("asks")
    private val json = Json { ignoreUnknownKeys = true }
    private val serializer = ListSerializer(Ask.serializer())

    val asks: Flow<List<Ask>> = context.asksStore.data.map { prefs ->
        prefs[key]?.let { runCatching { json.decodeFromString(serializer, it) }.getOrNull() } ?: emptyList()
    }

    suspend fun save(asks: List<Ask>) {
        context.asksStore.edit { it[key] = json.encodeToString(serializer, asks.take(MAX)) }
    }

    companion object {
        const val MAX = 50
    }
}
