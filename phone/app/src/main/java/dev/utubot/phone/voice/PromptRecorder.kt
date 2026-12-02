package dev.utubot.phone.voice

import dev.utubot.phone.audio.SAMPLE_RATE
import dev.utubot.phone.audio.wavOf
import java.io.ByteArrayOutputStream
import kotlin.math.sqrt

private const val SILENCE_THRESHOLD = 500
private const val MIN_SPEECH_MS = 500L
private const val MS_PER_SECOND = 1000L
private const val LEVEL_FULL_SCALE = 6

/** Speech starts after this long at or over [SPEECH_ON] (a cough is shorter). */
private const val SPEECH_ONSET_MS = 200L
private const val SPEECH_ON = 0.5f

/** Silence is below [SPEECH_OFF]; between the two thresholds the state holds (hysteresis). */
private const val SPEECH_OFF = 0.35f

/** The end of speech: the user's "Stop after silence" setting, 1.0 to 3.0 s in 0.25 steps; the default is 1.5 s. */
const val DEFAULT_SILENCE_END_MS = 1500
const val MIN_SILENCE_END_MS = 1000
const val MAX_SILENCE_END_MS = 3000
const val SILENCE_END_STEP_MS = 250

fun clampSilenceEndMs(ms: Int): Int {
    val steps = Math.round((ms - MIN_SILENCE_END_MS).toDouble() / SILENCE_END_STEP_MS).toInt()
    return (MIN_SILENCE_END_MS + steps * SILENCE_END_STEP_MS).coerceIn(MIN_SILENCE_END_MS, MAX_SILENCE_END_MS)
}

/** Speech probability (0 to 1) of one 512-sample chunk; the neural end-of-speech detector behind the recorder. */
fun interface SpeechProbability {
    fun probability(chunk: FloatArray): Float
}

enum class EndReason { USER_DONE, USER_CANCEL, SILENCE, TIMEOUT }

class PromptResult(val wav: ByteArray, val reason: EndReason, val durationMs: Long)

/**
 * Prompt capture. With a [speech] model, speech starts after 200 ms at probability 0.5 or more, and the recording ends after
 * [silenceEndMs] below 0.35 (hysteresis). Without one (the model failed to load) the loudness gate decides, as before.
 * A timeout caps it, and the minimum speech rule and the pre-roll are the same either way.
 * Time is counted in samples, so it needs no clock.
 */
class PromptRecorder(
    private val timeoutS: Int,
    private val silenceEndMs: Long = DEFAULT_SILENCE_END_MS.toLong(),
    private val speech: SpeechProbability? = null,
) {
    private val pcm = ByteArrayOutputStream()
    private var samples = 0L
    private var lastSpeechMs = 0L
    private var speaking = false
    private var finished = false
    private val chunk = FloatArray(SPEECH_CHUNK_SAMPLES)
    private var chunkFill = 0
    private var onsetMs = -1L
    private var onsetCandidate = false

    /** Whether the end of speech comes from the neural model (true) or the loudness gate (false). */
    val neural: Boolean get() = speech != null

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
        val model = speech
        if (model == null) {
            if (energy > SILENCE_THRESHOLD) {
                lastSpeechMs = now
                speaking = true
            }
        } else {
            scoreChunks(frame, count, model, now)
        }
        if (speaking && now > MIN_SPEECH_MS && now - lastSpeechMs > silenceEndMs) {
            return finish(EndReason.SILENCE)
        }
        for (i in 0 until count) {
            pcm.write(frame[i].toInt() and 0xFF)
            pcm.write(frame[i].toInt() shr 8 and 0xFF)
        }
        samples += count
        if (elapsedMs >= timeoutS * MS_PER_SECOND) return finish(EndReason.TIMEOUT)
        return null
    }

    private fun scoreChunks(frame: ShortArray, count: Int, model: SpeechProbability, now: Long) {
        for (i in 0 until count) {
            chunk[chunkFill++] = frame[i] / 32768f
            if (chunkFill < SPEECH_CHUNK_SAMPLES) continue
            chunkFill = 0
            val chunkEndMs = now - (count - i - 1) * MS_PER_SECOND / SAMPLE_RATE
            val probability = model.probability(chunk)
            if (!speaking) {
                if (probability >= SPEECH_ON) {
                    if (!onsetCandidate) onsetMs = chunkEndMs
                    onsetCandidate = true
                    if (chunkEndMs - onsetMs >= SPEECH_ONSET_MS) {
                        speaking = true
                        lastSpeechMs = chunkEndMs
                    }
                } else {
                    onsetCandidate = false
                }
            } else if (probability >= SPEECH_OFF) {
                lastSpeechMs = chunkEndMs
            }
        }
    }

    fun finish(reason: EndReason): PromptResult {
        finished = true
        return PromptResult(wavOf(pcm.toByteArray()), reason, elapsedMs)
    }
}
