package dev.utubot.phone.voice

import android.content.Context
import dev.utubot.phone.net.PhoneApi
import dev.utubot.phone.net.UtubotApi
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch
import okhttp3.HttpUrl

/** At most one automatic upload of the voice log per this long, for the whole app process. */
const val VOICE_LOG_MIN_INTERVAL_MS = 10 * 60 * 1000L

/** What makes the phone send its voice log without being asked. */
enum class VoiceLogTrigger {
    MicOpenFailed,
    SilentMicrophone,
    TooLittleVoice,
    HeldQuestion,
    SpeechRouteError,
    ResumeFailed,
}

/** The reason codes the intent gate and the page use for a held question; anything else is not logged. */
val HELD_QUESTION_REASONS = setOf(
    "empty", "wake", "filler", "long", "question-start", "question-mark", "short",
    "judge-clear", "judge-unclear", "judge-timeout", "judge-error", "own-voice",
)

/** The automatic-upload window, one for the process: every microphone open and every sender shares it. */
object VoiceLogWindow {
    private var lastMs: Long? = null

    /** Takes the window at [now] unless one was taken less than [VOICE_LOG_MIN_INTERVAL_MS] ago; the check and the set are one step. */
    @Synchronized
    fun claim(now: Long): Boolean {
        val last = lastMs
        if (last != null && now - last < VOICE_LOG_MIN_INTERVAL_MS) return false
        lastMs = now
        return true
    }

    @Synchronized
    internal fun forgetForTests() {
        lastMs = null
    }
}

/**
 * Sends the voice log to the server: on request ([sendNow]) at once, and for a trigger ([sendFor]) at most once per
 * [VOICE_LOG_MIN_INTERVAL_MS] across the process. The window starts with the attempt, so a failed upload waits for the next window.
 */
class VoiceLogSender(
    private val buffer: VoiceLogBuffer,
    private val api: () -> PhoneApi,
    private val appVersion: () -> String,
    private val clock: () -> Long = System::currentTimeMillis,
) {
    /** Uploads the buffer now; false when the buffer is empty (nothing sent). A failure is thrown to the caller. */
    suspend fun sendNow(): Boolean = upload()

    /** Uploads the buffer for [trigger] unless the window is taken; true when it was sent. An empty buffer takes no window. */
    suspend fun sendFor(trigger: VoiceLogTrigger): Boolean {
        if (buffer.size() == 0) return false
        if (!VoiceLogWindow.claim(clock())) return false
        return upload()
    }

    private suspend fun upload(): Boolean {
        val lines = buffer.snapshot()
        if (lines.isEmpty()) return false
        api().uploadVoiceLog(lines.joinToString("\n"), appVersion())
        return true
    }
}

/** The app's voice log sender for [server] and [token]: the shared buffer, this app's version name. */
fun voiceLogSender(context: Context, server: HttpUrl, token: String): VoiceLogSender =
    VoiceLogSender(
        VoiceLogBuffer.shared,
        { UtubotApi(server, token) },
        { context.packageManager.getPackageInfo(context.packageName, 0).versionName.orEmpty() },
    )

/** Sends the voice log for [trigger] and logs the outcome; a failure is logged as its class and status, never its message. */
suspend fun sendLogged(sender: VoiceLogSender, trigger: VoiceLogTrigger): Boolean =
    runCatching { sender.sendFor(trigger) }
        .onSuccess { if (it) VoiceLog.i("voice log sent for ${trigger.name}") }
        .onFailure { VoiceLog.failed("Voice log not sent", it) }
        .getOrDefault(false)

/** Automatic uploads run here, not in a service scope: a claimed window must finish its upload even when the service stops. */
object VoiceLogUploads {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)

    fun send(sender: VoiceLogSender, trigger: VoiceLogTrigger) {
        scope.launch { sendLogged(sender, trigger) }
    }
}
