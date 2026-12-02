package dev.utubot.phone.voice

import android.content.Context
import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.booleanPreferencesKey
import androidx.datastore.preferences.core.floatPreferencesKey
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.intPreferencesKey
import androidx.datastore.preferences.core.stringPreferencesKey
import androidx.datastore.preferences.preferencesDataStore
import dev.utubot.phone.ui.ThemeMode
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.map

private val Context.voiceStore: DataStore<Preferences> by preferencesDataStore(name = "utubot_voice")

const val DEFAULT_PROMPT_TIMEOUT_S = 15
const val MIN_PROMPT_TIMEOUT_S = 5
const val MAX_PROMPT_TIMEOUT_S = 60

const val DEFAULT_KEEP_LISTENING_S = 8
const val MAX_KEEP_LISTENING_S = 30

private const val LEGACY_KEY_SUFFIX = "_access_key"

/** Wait after the app's own audio ends before the wake word listens again, so the tail of its voice is not scored. */
const val PLAYBACK_HOLD_OFF_MS = 400L

/** While the app speaks, the wake word only counts above this score (the app's own voice leaks into the microphone). */
const val BARGE_IN_THRESHOLD = 0.85f

/** The app's own volume (0 to 1) for the whole of its playback while a wake word listens through it, so a spoken wake word stands out. */
const val BARGE_IN_DUCK_VOLUME = 0.7f

/** How easily the wake word triggers; the model's meta file maps each level to a threshold. */
enum class Sensitivity(val label: String) {
    Low("Low"),
    Medium("Medium"),
    High("High");

    companion object {
        fun fromParam(value: String?): Sensitivity = entries.firstOrNull { it.name == value } ?: Medium
    }
}

/** The input gain the user can pick (the Samsung microphone can be quiet); 1 is no gain. */
const val MIN_INPUT_GAIN = 0.5f
const val MAX_INPUT_GAIN = 4f
const val DEFAULT_INPUT_GAIN = 1f

data class VoiceSettings(
    val wakeWordEnabled: Boolean = true,
    val sensitivity: Sensitivity = Sensitivity.Medium,
    val promptTimeoutS: Int = DEFAULT_PROMPT_TIMEOUT_S,
    val readAloud: Boolean = true,
    val themeMode: ThemeMode = ThemeMode.Auto,
    val micSource: MicSource = MicSource.VoiceRecognition,
    val inputGain: Float = DEFAULT_INPUT_GAIN,
    val keepListeningS: Int = DEFAULT_KEEP_LISTENING_S,
) {
    val wakeWordConfigured: Boolean get() = wakeWordEnabled
}

fun clampTimeout(seconds: Int): Int = seconds.coerceIn(MIN_PROMPT_TIMEOUT_S, MAX_PROMPT_TIMEOUT_S)

fun clampInputGain(gain: Float): Float = gain.coerceIn(MIN_INPUT_GAIN, MAX_INPUT_GAIN)

/** Seconds the phone listens for a follow-up after a spoken answer; 0 turns the window off. */
fun clampKeepListening(seconds: Int): Int = seconds.coerceIn(0, MAX_KEEP_LISTENING_S)

/** Applies the settings the running detector reads; a null detector (not loaded yet, or wake word off) takes them later. */
fun applyVoiceSettings(detector: OpenWakeWordDetector?, value: VoiceSettings) =
    applySliders(detector, value.sensitivity, value.inputGain)

/** Live sensitivity and gain of the running detector (the Settings sliders); a null detector takes them when it loads. */
fun applySliders(detector: OpenWakeWordDetector?, sensitivity: Sensitivity, gain: Float) {
    detector?.sensitivity = sensitivity
    detector?.gain = gain
}

class VoiceSettingsStore internal constructor(private val store: DataStore<Preferences>) {
    constructor(context: Context) : this(context.voiceStore)

    private val sensitivity = stringPreferencesKey("wake_sensitivity")
    private val wake = booleanPreferencesKey("wake_word_enabled")
    private val timeout = intPreferencesKey("prompt_timeout_s")
    private val aloud = booleanPreferencesKey("read_aloud")
    private val theme = stringPreferencesKey("theme_mode")
    private val sourceKey = stringPreferencesKey("mic_source")
    private val gain = floatPreferencesKey("input_gain")
    private val keepListening = intPreferencesKey("keep_listening_s")

    val settings: Flow<VoiceSettings> = store.data.map { prefs ->
        val defaults = VoiceSettings()
        VoiceSettings(
            wakeWordEnabled = prefs[wake] ?: defaults.wakeWordEnabled,
            sensitivity = Sensitivity.fromParam(prefs[sensitivity]),
            promptTimeoutS = clampTimeout(prefs[timeout] ?: defaults.promptTimeoutS),
            readAloud = prefs[aloud] ?: defaults.readAloud,
            themeMode = ThemeMode.fromParam(prefs[theme]),
            micSource = MicSource.fromParam(prefs[sourceKey]),
            inputGain = clampInputGain(prefs[gain] ?: defaults.inputGain),
            keepListeningS = clampKeepListening(prefs[keepListening] ?: defaults.keepListeningS),
        )
    }

    /** The old wake word engine's access key is ignored; this removes it (and any key like it) from the store. */
    suspend fun dropLegacyKey() {
        store.edit { dropLegacyKeys(it) }
    }

    private fun dropLegacyKeys(prefs: androidx.datastore.preferences.core.MutablePreferences) {
        prefs.asMap().keys.filter { it.name.endsWith(LEGACY_KEY_SUFFIX) }.forEach { prefs.remove(it) }
    }

    suspend fun saveMicSource(source: MicSource) {
        store.edit { it[sourceKey] = source.name }
    }

    suspend fun save(value: VoiceSettings) {
        store.edit {
            dropLegacyKeys(it)
            it[wake] = value.wakeWordEnabled
            it[sensitivity] = value.sensitivity.name
            it[timeout] = clampTimeout(value.promptTimeoutS)
            it[aloud] = value.readAloud
            it[theme] = value.themeMode.param
            it[sourceKey] = value.micSource.name
            it[gain] = clampInputGain(value.inputGain)
            it[keepListening] = clampKeepListening(value.keepListeningS)
        }
    }
}
