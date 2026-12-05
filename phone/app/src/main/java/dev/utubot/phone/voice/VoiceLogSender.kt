package dev.utubot.phone.voice

import dev.utubot.phone.net.PhoneApi

/** At most one automatic upload of the voice log per this long. */
const val VOICE_LOG_MIN_INTERVAL_MS = 10 * 60 * 1000L

/** What makes the phone send its voice log without being asked. */
enum class VoiceLogTrigger {
    MicOpenFailed,
    SilentMicrophone,
    TooLittleVoice,
    HeldQuestion,
    SpeechRouteError,
}

/**
 * Sends the voice log to the server: on request ([sendNow]) at once, and for a trigger ([sendFor]) at most once per
 * [VOICE_LOG_MIN_INTERVAL_MS]. The window starts with the attempt, so a failed upload waits for the next window.
 */
class VoiceLogSender(
    private val buffer: VoiceLogBuffer,
    private val api: () -> PhoneApi,
    private val appVersion: () -> String,
    private val clock: () -> Long = System::currentTimeMillis,
) {
    private var lastAutomaticMs: Long? = null

    /** Uploads the buffer now; the answer tells whether the server took it (a failure is thrown to the caller). */
    suspend fun sendNow() {
        upload()
    }

    /** Uploads the buffer for [trigger] unless one was sent in the last [VOICE_LOG_MIN_INTERVAL_MS]; true when it was sent. */
    suspend fun sendFor(trigger: VoiceLogTrigger): Boolean {
        val now = clock()
        val last = lastAutomaticMs
        if (last != null && now - last < VOICE_LOG_MIN_INTERVAL_MS) return false
        lastAutomaticMs = now
        upload()
        return true
    }

    private suspend fun upload() {
        val lines = buffer.snapshot()
        if (lines.isEmpty()) return
        api().uploadVoiceLog(lines.joinToString("\n"), appVersion())
    }
}
