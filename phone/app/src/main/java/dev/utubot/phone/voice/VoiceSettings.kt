package dev.utubot.phone.voice

import android.content.Context
import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.booleanPreferencesKey
import androidx.datastore.preferences.core.floatPreferencesKey
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.intPreferencesKey
import androidx.datastore.preferences.core.longPreferencesKey
import androidx.datastore.preferences.core.stringPreferencesKey
import androidx.datastore.preferences.preferencesDataStore
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.map

/** The one stored file the voice settings and the app settings ([dev.utubot.phone.data.AppSettingsStore]) read and write. */
internal val Context.voiceStore: DataStore<Preferences> by preferencesDataStore(name = "utubot_voice")

/** The longest one recording may run (the cap of `[listen] max_record_s`); 240 s of 16 kHz mono is 7.7 MB, under the 8 MiB upload limit. */
const val DEFAULT_MAX_RECORD_S = 240
const val MIN_MAX_RECORD_S = 5
const val MAX_MAX_RECORD_S = 240

/** The prompt timeout in seconds; 0 is off (the recording ends only by a tap, a wake phrase or the cap). */
const val DEFAULT_PROMPT_TIMEOUT_S = 0
const val MIN_PROMPT_TIMEOUT_S = 0
const val MAX_PROMPT_TIMEOUT_S = 300

/** The value an earlier release stored as its default; before the timeout was saved once, a stored 15 is read as not set. */
private const val LEGACY_PROMPT_TIMEOUT_DEFAULT_S = 15

/** A stored timeout, or null when it is not set (an install that never saved it and kept the old default of 15). */
fun promptTimeout(stored: Int?, saved: Boolean): Int? =
    stored?.takeIf { saved || it != LEGACY_PROMPT_TIMEOUT_DEFAULT_S }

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

/** Where the wake word listens: always (the service outlives the screen), or only while the app is on screen. */
enum class ListenScope(val param: String) {
    Always("always"),
    ForegroundOnly("foreground");

    companion object {
        val DEFAULT = Always

        fun fromParam(value: String?): ListenScope = entries.firstOrNull { it.param == value } ?: DEFAULT
    }
}

/** The input gain the user can pick (the Samsung microphone can be quiet); 1 is no gain. */
const val MIN_INPUT_GAIN = 0.5f
const val MAX_INPUT_GAIN = 4f
const val DEFAULT_INPUT_GAIN = 1f
const val INPUT_GAIN_HINT = "Scales the sound before the wake word model. The model copes with quiet voices on its own, so leave it at 1.0x unless the diagnostics line in Settings shows a very low level."

/**
 * How long a spoken or typed question waits before it is sent; 0 sends at once. The three numbers are the page's
 * `SEND_AFTER_DEFAULT_S`, `SEND_AFTER_MIN_S` and `SEND_AFTER_MAX_S` (`ai-backend/src/utubot/web/ui/js/phone/logic.js`):
 * the shell only passes the value on, the page clamps it the same way.
 */
const val DEFAULT_SEND_AFTER_S = 3
const val MIN_SEND_AFTER_S = 0
const val MAX_SEND_AFTER_S = 10

fun clampSendAfter(seconds: Int): Int = seconds.coerceIn(MIN_SEND_AFTER_S, MAX_SEND_AFTER_S)

/** How much of a spoken answer the phone reads aloud; Off reads nothing. */
enum class SpokenDetail(val label: String, val param: String) {
    Off("Off", "off"),
    Short("Short", "short"),
    Medium("Medium", "medium"),
    Full("Full", "full");

    companion object {
        val DEFAULT = Medium

        fun fromParam(value: String?): SpokenDetail = entries.firstOrNull { it.param == value } ?: DEFAULT

        /** The level an older boolean "read answers aloud" setting maps to. */
        fun fromReadAloud(readAloud: Boolean): SpokenDetail = if (readAloud) Medium else Off
    }
}

data class VoiceSettings(
    val wakeWordEnabled: Boolean = true,
    val wakePausedUntilMs: Long = 0L,
    val sensitivity: Sensitivity = Sensitivity.Medium,
    val maxRecordS: Int = DEFAULT_MAX_RECORD_S,
    val promptTimeoutS: Int = DEFAULT_PROMPT_TIMEOUT_S,
    val spokenDetail: SpokenDetail = SpokenDetail.DEFAULT,
    val sendAfterS: Int = DEFAULT_SEND_AFTER_S,
    val micSource: MicSource = MicSource.VoiceRecognition,
    val inputGain: Float = DEFAULT_INPUT_GAIN,
    val releaseMicForOtherApps: Boolean = true,
    val listenScope: ListenScope = ListenScope.DEFAULT,
    val sleepAfterMin: Int = DEFAULT_SLEEP_AFTER_MIN,
    val sleepAwakeWhileCharging: Boolean = false,
)

fun clampMaxRecord(seconds: Int): Int = seconds.coerceIn(MIN_MAX_RECORD_S, MAX_MAX_RECORD_S)

/** 0 is off; anything else is kept within the range. */
fun clampTimeout(seconds: Int): Int = seconds.coerceIn(MIN_PROMPT_TIMEOUT_S, MAX_PROMPT_TIMEOUT_S)

/** The Settings label of the prompt timeout: "Off" at 0, else the seconds. */
fun promptTimeoutLabel(seconds: Int): String = if (seconds == 0) "Off" else "$seconds s"

/** The Settings label of the send-after wait: "At once" at 0, else the seconds. */
fun sendAfterLabel(seconds: Int): String = if (seconds == 0) "At once" else "$seconds s"

fun clampInputGain(gain: Float): Float = gain.coerceIn(MIN_INPUT_GAIN, MAX_INPUT_GAIN)

/** Applies the settings the running detector reads; a null detector (not loaded yet, or wake word off) takes them later. */
fun applyVoiceSettings(detector: OpenWakeWordDetector?, value: VoiceSettings) =
    applySliders(detector, value.sensitivity, value.inputGain)

/** Live sensitivity and gain of the running detector (the Settings sliders); a null detector takes them when it loads. */
fun applySliders(detector: OpenWakeWordDetector?, sensitivity: Sensitivity, gain: Float) {
    detector?.sensitivity = sensitivity
    detector?.gain = gain
}

class VoiceSettingsStore internal constructor(private val store: DataStore<Preferences>, private val debuggable: Boolean = false) {
    constructor(context: Context) : this(context.voiceStore, context.isDebuggable())

    private val sensitivity = stringPreferencesKey("wake_sensitivity")
    private val wake = booleanPreferencesKey("wake_word_enabled")
    private val pausedUntil = longPreferencesKey("wake_paused_until_ms")
    private val maxRecord = intPreferencesKey("max_record_s")
    private val aloud = booleanPreferencesKey("read_aloud")
    private val spoken = stringPreferencesKey("spoken_detail")
    private val sendAfter = intPreferencesKey("send_after_s")
    private val timeout = intPreferencesKey("prompt_timeout_s")
    private val timeoutSet = booleanPreferencesKey("prompt_timeout_set")
    private val sourceKey = stringPreferencesKey("mic_source")
    private val gain = floatPreferencesKey("input_gain")
    /** Stored only when the user turned the release off; no value means the default (on). */
    private val micReleaseOff = booleanPreferencesKey("mic_release_off")
    private val scopeKey = stringPreferencesKey("listen_scope")
    private val sleepAfter = intPreferencesKey("sleep_after_min")
    private val sleepAwakeCharging = booleanPreferencesKey("sleep_awake_charging")

    val settings: Flow<VoiceSettings> = store.data.map { prefs ->
        val defaults = VoiceSettings()
        VoiceSettings(
            wakeWordEnabled = prefs[wake] ?: defaults.wakeWordEnabled,
            wakePausedUntilMs = prefs[pausedUntil] ?: defaults.wakePausedUntilMs,
            sensitivity = Sensitivity.fromParam(prefs[sensitivity]),
            maxRecordS = clampMaxRecord(prefs[maxRecord] ?: defaults.maxRecordS),
            promptTimeoutS = clampTimeout(promptTimeout(prefs[timeout], prefs[timeoutSet] == true) ?: defaults.promptTimeoutS),
            spokenDetail = prefs[spoken]?.let { SpokenDetail.fromParam(it) }
                ?: prefs[aloud]?.let { SpokenDetail.fromReadAloud(it) }
                ?: defaults.spokenDetail,
            sendAfterS = clampSendAfter(prefs[sendAfter] ?: defaults.sendAfterS),
            micSource = MicSource.fromParam(prefs[sourceKey], debuggable),
            inputGain = clampInputGain(prefs[gain] ?: defaults.inputGain),
            releaseMicForOtherApps = prefs[micReleaseOff] != true,
            listenScope = ListenScope.fromParam(prefs[scopeKey]),
            sleepAfterMin = clampSleepAfter(prefs[sleepAfter] ?: defaults.sleepAfterMin),
            sleepAwakeWhileCharging = prefs[sleepAwakeCharging] ?: defaults.sleepAwakeWhileCharging,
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

    suspend fun savePausedUntil(ms: Long) {
        store.edit { if (ms == 0L) it.remove(pausedUntil) else it[pausedUntil] = ms }
    }

    suspend fun save(value: VoiceSettings) {
        store.edit {
            dropLegacyKeys(it)
            it[wake] = value.wakeWordEnabled
            if (value.wakePausedUntilMs == 0L) it.remove(pausedUntil) else it[pausedUntil] = value.wakePausedUntilMs
            it[sensitivity] = value.sensitivity.name
            it[maxRecord] = clampMaxRecord(value.maxRecordS)
            it[timeout] = clampTimeout(value.promptTimeoutS)
            it[timeoutSet] = true
            it[spoken] = value.spokenDetail.param
            it[sendAfter] = clampSendAfter(value.sendAfterS)
            it[sourceKey] = value.micSource.name
            it[gain] = clampInputGain(value.inputGain)
            if (value.releaseMicForOtherApps) it.remove(micReleaseOff) else it[micReleaseOff] = true
            it[scopeKey] = value.listenScope.param
            it[sleepAfter] = clampSleepAfter(value.sleepAfterMin)
            it[sleepAwakeCharging] = value.sleepAwakeWhileCharging
        }
    }
}
