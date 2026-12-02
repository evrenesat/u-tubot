package dev.utubot.phone.voice

import dev.utubot.phone.audio.SAMPLE_RATE
import dev.utubot.phone.audio.wavOf
import java.io.ByteArrayOutputStream
import kotlin.math.sqrt

private const val SILENCE_THRESHOLD = 500
private const val SILENCE_DURATION_MS = 1500L
private const val MIN_SPEECH_MS = 500L
private const val MS_PER_SECOND = 1000L
private const val LEVEL_FULL_SCALE = 6

enum class EndReason { USER_DONE, USER_CANCEL, SILENCE, TIMEOUT, NO_SPEECH }

class PromptResult(val wav: ByteArray, val reason: EndReason, val durationMs: Long)

/**
 * Prompt capture: energy VAD, 1.5 s of silence after speech ends it, a timeout caps it.
 * Time is counted in samples, so it needs no clock.
 */
class PromptRecorder(private val timeoutS: Int, private val noSpeechAfterMs: Long? = null) {
    private val pcm = ByteArrayOutputStream()
    private var samples = 0L
    private var lastSpeechMs = 0L
    private var speaking = false
    private var finished = false

    val elapsedMs: Long get() = samples * MS_PER_SECOND / SAMPLE_RATE

    /** The last frame's loudness from 0 to 1, for a live meter. */
    var level = 0f
        private set

    fun processFrame(frame: ShortArray, count: Int = frame.size): PromptResult? {
        if (finished) return null
        var sumSquares = 0L
        for (i in 0 until count) sumSquares += frame[i].toLong() * frame[i]
        val energy = if (count > 0) sqrt(sumSquares.toDouble() / count).toInt() else 0
        level = (energy.toFloat() / (SILENCE_THRESHOLD * LEVEL_FULL_SCALE)).coerceIn(0f, 1f)
        val now = (samples + count) * MS_PER_SECOND / SAMPLE_RATE
        if (energy > SILENCE_THRESHOLD) {
            lastSpeechMs = now
            speaking = true
        }
        if (speaking && now > MIN_SPEECH_MS && now - lastSpeechMs > SILENCE_DURATION_MS) {
            return finish(EndReason.SILENCE)
        }
        if (!speaking && noSpeechAfterMs != null && now >= noSpeechAfterMs) return finish(EndReason.NO_SPEECH)
        for (i in 0 until count) {
            pcm.write(frame[i].toInt() and 0xFF)
            pcm.write(frame[i].toInt() shr 8 and 0xFF)
        }
        samples += count
        if (elapsedMs >= timeoutS * MS_PER_SECOND) return finish(EndReason.TIMEOUT)
        return null
    }

    fun finish(reason: EndReason): PromptResult {
        finished = true
        return PromptResult(wavOf(pcm.toByteArray()), reason, elapsedMs)
    }
}
