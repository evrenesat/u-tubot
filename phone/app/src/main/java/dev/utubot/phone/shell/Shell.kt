package dev.utubot.phone.shell

import dev.utubot.phone.ui.ThemeMode
import dev.utubot.phone.voice.LEVEL_STEPS
import dev.utubot.phone.voice.Onset
import dev.utubot.phone.voice.PlaybackGate
import dev.utubot.phone.voice.Speaker
import dev.utubot.phone.voice.SpokenDetail
import dev.utubot.phone.voice.PAUSE_REASON_PAGE
import dev.utubot.phone.voice.VoiceHub
import dev.utubot.phone.voice.VoiceState
import dev.utubot.phone.voice.WakeMode
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import okhttp3.HttpUrl
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull

const val PHONE_PATH = "phone/"
const val BRIDGE_NAME = "UtubotNative"
private const val LINE_SEPARATOR = " "
private const val PARAGRAPH_SEPARATOR = " "

const val THEME_QUERY = "theme"
const val SPOKEN_QUERY = "spoken"

/** The page address: the theme and the spoken-answer level, so the page starts with the level before any message. */
fun phoneUrl(server: HttpUrl, theme: ThemeMode = ThemeMode.Auto, spoken: SpokenDetail = SpokenDetail.DEFAULT): HttpUrl =
    server.newBuilder()
        .addPathSegments(PHONE_PATH)
        .addQueryParameter(THEME_QUERY, theme.param)
        .addQueryParameter(SPOKEN_QUERY, spoken.param)
        .build()

/** The server's own page, wherever the server sits: a prefix such as `/utubot` is part of [phoneUrl]'s path. */
fun isPhonePage(url: String?, server: HttpUrl): Boolean {
    val parsed = url?.toHttpUrlOrNull() ?: return false
    return parsed.encodedPath == phoneUrl(server).encodedPath
}

/** Same scheme, host and port: the only pages that may see the native bridge or stay inside the shell. */
fun sameOrigin(url: String?, server: HttpUrl): Boolean {
    val parsed = url?.toHttpUrlOrNull() ?: return false
    return parsed.scheme == server.scheme && parsed.host == server.host && parsed.port == server.port
}

/** A string literal safe to paste into JavaScript source. */
fun jsString(text: String): String =
    JsonPrimitive(text).toString().replace(LINE_SEPARATOR, "\\u2028").replace(PARAGRAPH_SEPARATOR, "\\u2029")

/**
 * The page's ask. [onset] is when the user started talking, with what started the turn; [language] is the language the
 * recogniser heard the question in, when the server said one. Both go as the turn's `meta`, so the page sends the
 * onset with the question and answers in that language (`ai/CONTRACT.md`, "Voice prompts"). An older page ignores the
 * third argument; a turn with neither keeps the two-argument call.
 */
fun askScript(text: String, mode: String = "auto", onset: Onset? = null, language: String? = null): String {
    val meta = buildJsonObject {
        onset?.let {
            put("onset_ago_ms", JsonPrimitive(it.agoMs))
            put("source", JsonPrimitive(it.source))
        }
        language?.trim()?.takeIf { it.isNotEmpty() }?.let { put("language", JsonPrimitive(it)) }
    }
    val metaJson = if (meta.isEmpty()) null else Json.encodeToString(meta)
    return "window.utubotPhone && window.utubotPhone.ask(${jsString(text)}, ${jsString(mode)}" +
        (metaJson?.let { ", $it" } ?: "") +
        ")"
}

fun askScript(text: String, mode: String = "auto", language: String): String =
    askScript(text, mode, onset = null, language = language)

/** Tells the page the spoken-answer level (off, short, medium, full) it sends with every question and speaks by. */
fun spokenDetailScript(level: SpokenDetail): String =
    "window.utubotPhone && window.utubotPhone.setSpokenDetail && window.utubotPhone.setSpokenDetail(${jsString(level.param)})"

/** Tells the page how long a spoken or typed question waits before it is sent; a page without the call ignores it. */
fun sendAfterScript(seconds: Int): String =
    "window.utubotPhone && window.utubotPhone.setSendAfter && window.utubotPhone.setSendAfter($seconds)"

fun voiceStateScript(state: String): String =
    "window.utubotPhone && window.utubotPhone.setVoiceState(${jsString(state)})"

fun voiceLevelScript(level: Float, elapsedS: Int): String =
    "window.utubotPhone && window.utubotPhone.setVoiceLevel && window.utubotPhone.setVoiceLevel($level, $elapsedS)"

/** Asks the page to lower (true) or restore (false) the volume of its own audio; a page without the call ignores it. */
fun duckScript(on: Boolean): String =
    "window.utubotPhone && window.utubotPhone.setDuck && window.utubotPhone.setDuck($on)"

/** Asks the page to enter (true) or leave (false) stand mode; a page without the call ignores it. */
fun standScript(on: Boolean): String =
    "window.utubotPhone && window.utubotPhone.setStand && window.utubotPhone.setStand($on)"

const val STOP_PLAYBACK_SCRIPT = "window.utubotPhone && window.utubotPhone.stopPlayback && window.utubotPhone.stopPlayback()"

fun voiceStateName(state: VoiceState): String = state.name.lowercase()

/** The wake-word state as the page reads it: on, off, or paused until a wall-clock time in ms. */
fun wakeModeName(mode: WakeMode): String = when (mode) {
    WakeMode.On -> "on"
    WakeMode.Off -> "off"
    is WakeMode.PausedUntil -> "paused:${mode.atMs}"
}

/** Hands native voice events to the page. [run] must evaluate on the WebView's main thread. */
class PagePort(private val run: (String) -> Unit) {
    private var lastState: String? = null
    private var lastLevel = -1 to -1
    private var lastStand: Boolean? = null

    /** A finished question, when its turn started and the language it was heard in; the page asks with all three. */
    fun transcript(text: String, onset: Onset? = null, language: String? = null) {
        if (text.isNotBlank()) run(askScript(text.trim(), onset = onset, language = language))
    }

    fun transcript(text: String, language: String) =
        transcript(text, onset = null, language = language)

    fun voiceState(state: VoiceState) {
        val name = voiceStateName(state)
        if (name == lastState) return
        lastState = name
        run(voiceStateScript(name))
    }

    /** The live input level (0..[LEVEL_STEPS]) and the seconds recorded so far; only changes are sent. */
    fun level(step: Int, elapsedS: Int) {
        if (step to elapsedS == lastLevel) return
        lastLevel = step to elapsedS
        run(voiceLevelScript(step.toFloat() / LEVEL_STEPS, elapsedS))
    }

    fun stopPlayback() = run(STOP_PLAYBACK_SCRIPT)

    fun duck(on: Boolean) = run(duckScript(on))

    fun stand(on: Boolean) {
        if (lastStand == on) return
        lastStand = on
        run(standScript(on))
    }

    fun spokenDetail(level: SpokenDetail) = run(spokenDetailScript(level))

    fun sendAfter(seconds: Int) = run(sendAfterScript(seconds))

    /** After a page load the page has forgotten the state. */
    fun resend() {
        lastState = null
        lastLevel = -1 to -1
        lastStand = null
    }
}

/** What a signed-in page can call. Every method is a no-op unless the current page is from the server origin. */
class NativeBridge(
    private val trusted: () -> Boolean,
    private val speaker: Speaker,
    private val scope: CoroutineScope,
    private val canSpeak: () -> Boolean,
    private val onStartVoice: () -> Unit,
    private val state: () -> VoiceState,
    private val gate: PlaybackGate = PlaybackGate { },
    private val phrase: () -> String = { "" },
    private val onSpoke: (String) -> Unit = { },
    private val onCancelVoice: () -> Unit = { },
    private val onStandExit: () -> Unit = { },
    private val mode: () -> WakeMode = { WakeMode.On },
) {
    @Volatile private var speaking: Job? = null
    private val generation = java.util.concurrent.atomic.AtomicInteger()

    @Synchronized
    @android.webkit.JavascriptInterface
    fun speak(text: String?) {
        if (!trusted() || text.isNullOrBlank() || !canSpeak()) return
        onSpoke(text)
        speaking?.cancel()
        val mine = generation.incrementAndGet()
        gate.start(PlaybackGate.TTS)
        speaking = scope.launch {
            try {
                speaker.speak(text)
            } finally {
                if (mine == generation.get()) gate.end(PlaybackGate.TTS)
            }
        }
    }

    @Synchronized
    @android.webkit.JavascriptInterface
    fun stopSpeaking() {
        if (!trusted()) return
        speaking?.cancel()
        generation.incrementAndGet()
        speaker.stop()
        gate.end(PlaybackGate.TTS)
    }

    /** The page's own audio (the server's voice) starts: from now on the voice loop must not record. */
    @android.webkit.JavascriptInterface
    fun playbackStarted() {
        if (trusted()) gate.start(PlaybackGate.PAGE)
    }

    @android.webkit.JavascriptInterface
    fun playbackEnded() {
        if (trusted()) gate.end(PlaybackGate.PAGE)
    }

    /** The text of the page's own audio (the server's voice), so the loop can drop a transcript that repeats it. */
    @android.webkit.JavascriptInterface
    fun spoke(text: String?) {
        if (trusted() && !text.isNullOrBlank()) onSpoke(text)
    }

    /** The cancel control next to the recording label. */
    @android.webkit.JavascriptInterface
    fun cancelVoice() {
        if (trusted()) onCancelVoice()
    }

    @android.webkit.JavascriptInterface
    fun startVoice() {
        if (trusted()) onStartVoice()
    }

    /** The phrase that wakes the phone ("hey jarvis"), or an empty text when no wake word is active. */
    @android.webkit.JavascriptInterface
    fun wakePhrase(): String = if (trusted()) phrase() else ""

    /** The wake-word state (on, off or paused:<end ms>), or an empty text to a page from elsewhere. */
    @android.webkit.JavascriptInterface
    fun wakeMode(): String = if (trusted()) wakeModeName(mode()) else ""

    @android.webkit.JavascriptInterface
    fun voiceState(): String = if (trusted()) voiceStateName(state()) else ""

    /** A text field on the page has focus: the voice service releases the microphone so keyboard dictation can use it. */
    @android.webkit.JavascriptInterface
    fun micPause() {
        if (trusted() && VoiceHub.releaseEnabled) VoiceHub.pause(PAUSE_REASON_PAGE)
    }

    @android.webkit.JavascriptInterface
    fun micResume() {
        if (trusted()) VoiceHub.resume(PAUSE_REASON_PAGE)
    }

    @android.webkit.JavascriptInterface
    fun standExit() {
        if (trusted()) onStandExit()
    }
}
