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

/** A signal that lasts this long after a silence means the microphone is ours again: only then does the back-off restart. */
const val SIGNAL_SUSTAIN_MS = 5_000L

private const val NOT_SET = Long.MIN_VALUE

enum class SilenceEvent { None, Silenced, Recovered }

/**
 * Tells a silenced microphone from a quiet room. Every live frame is fed with its time. A run of zero frames of at least [windowMs]
 * is [SilenceEvent.Silenced]: the owner releases the microphone, and a retry (a reopened capture) is judged again the same way.
 * A frame with signal after a silence is [SilenceEvent.Recovered]; the back-off restarts only after [SIGNAL_SUSTAIN_MS] of signal.
 * Times are plain longs (NOT_SET marks none), so a frame allocates nothing.
 */
class SilenceWatch(private val windowMs: Long = SILENCE_WINDOW_MS) {
    private var zeroSince = NOT_SET
    private var lastFrame = NOT_SET
    private var signalSince = NOT_SET

    /** True from a silenced event until a frame with signal. */
    var silent: Boolean = false
        private set

    /** How many retries have failed since the last sustained signal: the back-off of the next retry grows with it. */
    var silencedCount: Int = 0
        private set

    fun frame(allZero: Boolean, now: Long): SilenceEvent {
        val previous = lastFrame
        lastFrame = now
        if (previous != NOT_SET && now - previous > SILENCE_GAP_MS) {
            zeroSince = NOT_SET
            signalSince = NOT_SET
        }
        if (!allZero) {
            zeroSince = NOT_SET
            if (signalSince == NOT_SET) signalSince = now
            if (now - signalSince >= SIGNAL_SUSTAIN_MS) silencedCount = 0
            if (!silent) return SilenceEvent.None
            silent = false
            return SilenceEvent.Recovered
        }
        signalSince = NOT_SET
        if (zeroSince == NOT_SET) zeroSince = now
        if (now - zeroSince < windowMs) return SilenceEvent.None
        zeroSince = NOT_SET
        silent = true
        silencedCount++
        return SilenceEvent.Silenced
    }

    /** The delay before the retry that follows the latest silenced event. */
    fun retryDelayMs(): Long = silenceRetryDelayMs(silencedCount - 1)
}
