package dev.utubot.phone.voice

/**
 * A live capture that delivers only zero samples for this long is taken by another app (Android 10+ feeds silence to the apps that
 * lose the microphone). A real quiet room reads rms of a few units, never exactly 0, so no room trips it.
 */
const val SILENCE_WINDOW_MS = 3_000L

/** The first retry after a silenced microphone; each further retry waits twice as long, up to [SILENCE_RETRY_MAX_MS]. */
const val SILENCE_RETRY_FIRST_MS = 10_000L
const val SILENCE_RETRY_MAX_MS = 60_000L
private const val SILENCE_MAX_DOUBLINGS = 3

fun silenceRetryDelayMs(retry: Int): Long = minOf(SILENCE_RETRY_FIRST_MS shl retry.coerceIn(0, SILENCE_MAX_DOUBLINGS), SILENCE_RETRY_MAX_MS)

/** True when every sample of the frame is exactly zero (an rms of zero). */
fun allZero(frame: ShortArray): Boolean {
    for (sample in frame) if (sample.toInt() != 0) return false
    return true
}

/** Frames are 80 ms apart; a longer gap (a pause, a release) breaks a run of zeros, so a reopened capture is judged from its own frames. */
const val SILENCE_GAP_MS = 1_000L

enum class SilenceEvent { None, Silenced, Recovered }

/**
 * Tells a silenced microphone from a quiet room. Every live frame is fed with its time. A run of zero frames of at least [windowMs]
 * is [SilenceEvent.Silenced]: the owner releases the microphone, and a retry (a reopened capture) is judged again the same way.
 * A frame with signal after a silence is [SilenceEvent.Recovered].
 */
class SilenceWatch(private val windowMs: Long = SILENCE_WINDOW_MS) {
    private var zeroSince: Long? = null
    private var lastFrame: Long? = null

    /** True from a silenced event until a frame with signal. */
    var silent: Boolean = false
        private set

    /** How many retries have failed since the last signal: the back-off of the next retry grows with it. */
    var silencedCount: Int = 0
        private set

    fun frame(allZero: Boolean, now: Long): SilenceEvent {
        val previous = lastFrame
        lastFrame = now
        if (previous != null && now - previous > SILENCE_GAP_MS) zeroSince = null
        if (!allZero) {
            zeroSince = null
            if (!silent) return SilenceEvent.None
            silent = false
            silencedCount = 0
            return SilenceEvent.Recovered
        }
        val since = zeroSince ?: now.also { zeroSince = it }
        if (now - since < windowMs) return SilenceEvent.None
        zeroSince = null
        silent = true
        silencedCount++
        return SilenceEvent.Silenced
    }

    /** The delay before the retry that follows the latest silenced event. */
    fun retryDelayMs(): Long = silenceRetryDelayMs(silencedCount - 1)
}
