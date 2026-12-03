package dev.utubot.phone.voice

import dev.utubot.phone.audio.SAMPLE_RATE
import dev.utubot.phone.audio.wavOf
import java.io.ByteArrayOutputStream
import kotlin.math.sqrt

private const val SPEECH_THRESHOLD = 500
private const val MS_PER_SECOND = 1000L
private const val LEVEL_FULL_SCALE = 6
private const val BYTES_PER_SAMPLE = 2

/** Fewer voiced milliseconds than this and the recording is taken as empty: nothing is sent to the speech route. */
const val MIN_VOICED_MS = 300L

enum class EndReason { USER_DONE, USER_CANCEL, WAKE_STOP, CAP, TIMEOUT }

class PromptResult(val wav: ByteArray, val reason: EndReason, val durationMs: Long, val voicedMs: Long)

/**
 * Explicit prompt capture: a recording runs until the user ends it (a tap, or the wake phrase again), cancels it, or it reaches
 * the cap. Nothing ends it on silence: a pause while thinking never cuts a sentence. Energy only feeds the level meter and
 * the voiced count that refuses empty audio. Time is counted in samples, so it needs no clock.
 *
 * A [timeoutS] above 0 ends it at that many seconds ([EndReason.TIMEOUT]) unless the cap is smaller, which then wins
 * ([EndReason.CAP]). 0 is off.
 */
class PromptRecorder(private val capS: Int, private val timeoutS: Int = 0) {
    private val pcm = ByteArrayOutputStream()
    private var samples = 0L
    private var pcmSamples = 0L
    private var voicedSamples = 0L
    private var finished = false

    val elapsedMs: Long get() = samples * MS_PER_SECOND / SAMPLE_RATE

    /** The second at which this recording ends by itself: the timeout when it is on and smaller than the cap, else the cap. */
    val limitS: Int get() = if (timeoutS in 1 until capS) timeoutS else capS

    /** The last frame's loudness from 0 to 1, for a live meter. */
    var level = 0f
        private set

    /** Audio from before the recording's start (a wake word's pre-roll): kept in the recording, not counted in its length or cap. */
    fun preroll(audio: ShortArray) {
        if (finished) return
        write(audio, audio.size, energyOf(audio, audio.size))
    }

    fun processFrame(frame: ShortArray, count: Int = frame.size): PromptResult? {
        if (finished) return null
        val energy = energyOf(frame, count)
        level = (energy.toFloat() / (SPEECH_THRESHOLD * LEVEL_FULL_SCALE)).coerceIn(0f, 1f)
        write(frame, count, energy)
        samples += count
        if (elapsedMs >= limitS * MS_PER_SECOND) return finish(if (limitS == capS) EndReason.CAP else EndReason.TIMEOUT)
        return null
    }

    private fun energyOf(frame: ShortArray, count: Int): Int {
        var sumSquares = 0L
        for (i in 0 until count) sumSquares += frame[i].toLong() * frame[i]
        return if (count > 0) sqrt(sumSquares.toDouble() / count).toInt() else 0
    }

    private fun write(frame: ShortArray, count: Int, energy: Int) {
        if (energy > SPEECH_THRESHOLD) voicedSamples += count
        for (i in 0 until count) {
            pcm.write(frame[i].toInt() and 0xFF)
            pcm.write(frame[i].toInt() shr 8 and 0xFF)
        }
        pcmSamples += count
    }

    /** Drops the last [ms] of audio (the wake phrase that ended the recording must not be sent). */
    fun trimTail(ms: Long) {
        val drop = (ms * SAMPLE_RATE / MS_PER_SECOND).coerceAtMost(pcmSamples)
        val keep = ((pcmSamples - drop) * BYTES_PER_SAMPLE).toInt()
        val bytes = pcm.toByteArray().copyOf(keep)
        pcm.reset()
        pcm.write(bytes)
        voicedSamples = voicedSamples.coerceAtMost(pcmSamples - drop)
        pcmSamples -= drop
        samples = (samples - drop).coerceAtLeast(0)
    }

    fun finish(reason: EndReason): PromptResult {
        finished = true
        val voicedMs = voicedSamples * MS_PER_SECOND / SAMPLE_RATE
        return PromptResult(wavOf(pcm.toByteArray()), reason, elapsedMs, voicedMs)
    }
}
