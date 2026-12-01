package dev.utubot.phone.shell

import dev.utubot.phone.ui.ThemeMode
import dev.utubot.phone.voice.Speaker
import dev.utubot.phone.voice.VoiceState
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonPrimitive
import okhttp3.HttpUrl
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull

const val PHONE_PATH = "phone/"
const val BRIDGE_NAME = "UtubotNative"
private const val LINE_SEPARATOR = " "
private const val PARAGRAPH_SEPARATOR = " "

const val THEME_QUERY = "theme"

fun phoneUrl(server: HttpUrl, theme: ThemeMode = ThemeMode.Auto): HttpUrl =
    server.newBuilder().addPathSegments(PHONE_PATH).addQueryParameter(THEME_QUERY, theme.param).build()

/** Same scheme, host and port: the only pages that may see the native bridge or stay inside the shell. */
fun sameOrigin(url: String?, server: HttpUrl): Boolean {
    val parsed = url?.toHttpUrlOrNull() ?: return false
    return parsed.scheme == server.scheme && parsed.host == server.host && parsed.port == server.port
}

/** A string literal safe to paste into JavaScript source. */
fun jsString(text: String): String =
    JsonPrimitive(text).toString().replace(LINE_SEPARATOR, "\\u2028").replace(PARAGRAPH_SEPARATOR, "\\u2029")

fun askScript(text: String, mode: String = "auto"): String =
    "window.utubotPhone && window.utubotPhone.ask(${jsString(text)}, ${jsString(mode)})"

fun voiceStateScript(state: String): String =
    "window.utubotPhone && window.utubotPhone.setVoiceState(${jsString(state)})"

fun voiceStateName(state: VoiceState): String = state.name.lowercase()

/** Hands native voice events to the page. [run] must evaluate on the WebView's main thread. */
class PagePort(private val run: (String) -> Unit) {
    private var lastState: String? = null

    fun transcript(text: String) {
        if (text.isNotBlank()) run(askScript(text.trim()))
    }

    fun voiceState(state: VoiceState) {
        val name = voiceStateName(state)
        if (name == lastState) return
        lastState = name
        run(voiceStateScript(name))
    }

    /** After a page load the page has forgotten the state. */
    fun resend() {
        lastState = null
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
) {
    private var speaking: Job? = null

    @android.webkit.JavascriptInterface
    fun speak(text: String?) {
        if (!trusted() || text.isNullOrBlank() || !canSpeak()) return
        speaking?.cancel()
        speaking = scope.launch { speaker.speak(text) }
    }

    @android.webkit.JavascriptInterface
    fun stopSpeaking() {
        if (!trusted()) return
        speaking?.cancel()
        speaker.stop()
    }

    @android.webkit.JavascriptInterface
    fun startVoice() {
        if (trusted()) onStartVoice()
    }

    @android.webkit.JavascriptInterface
    fun voiceState(): String = if (trusted()) voiceStateName(state()) else ""
}
