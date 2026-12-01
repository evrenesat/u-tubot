package dev.utubot.phone.voice

import android.content.Context
import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.booleanPreferencesKey
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.intPreferencesKey
import androidx.datastore.preferences.core.stringPreferencesKey
import androidx.datastore.preferences.preferencesDataStore
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.map

private val Context.voiceStore: DataStore<Preferences> by preferencesDataStore(name = "utubot_voice")

const val DEFAULT_PROMPT_TIMEOUT_S = 15
const val MIN_PROMPT_TIMEOUT_S = 5
const val MAX_PROMPT_TIMEOUT_S = 60

data class VoiceSettings(
    val porcupineAccessKey: String = "",
    val wakeWordEnabled: Boolean = true,
    val promptTimeoutS: Int = DEFAULT_PROMPT_TIMEOUT_S,
    val readAloud: Boolean = true,
) {
    val wakeWordConfigured: Boolean get() = wakeWordEnabled && porcupineAccessKey.isNotBlank()
}

fun clampTimeout(seconds: Int): Int = seconds.coerceIn(MIN_PROMPT_TIMEOUT_S, MAX_PROMPT_TIMEOUT_S)

class VoiceSettingsStore(private val context: Context) {
    private val key = stringPreferencesKey("porcupine_access_key")
    private val wake = booleanPreferencesKey("wake_word_enabled")
    private val timeout = intPreferencesKey("prompt_timeout_s")
    private val aloud = booleanPreferencesKey("read_aloud")

    val settings: Flow<VoiceSettings> = context.voiceStore.data.map { prefs ->
        val defaults = VoiceSettings()
        VoiceSettings(
            porcupineAccessKey = prefs[key] ?: defaults.porcupineAccessKey,
            wakeWordEnabled = prefs[wake] ?: defaults.wakeWordEnabled,
            promptTimeoutS = clampTimeout(prefs[timeout] ?: defaults.promptTimeoutS),
            readAloud = prefs[aloud] ?: defaults.readAloud,
        )
    }

    suspend fun save(value: VoiceSettings) {
        context.voiceStore.edit {
            it[key] = value.porcupineAccessKey.trim()
            it[wake] = value.wakeWordEnabled
            it[timeout] = clampTimeout(value.promptTimeoutS)
            it[aloud] = value.readAloud
        }
    }
}
