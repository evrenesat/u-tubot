package dev.utubot.phone.voice

import dev.utubot.phone.audio.SAMPLE_RATE
import dev.utubot.phone.audio.wavOf
import java.io.ByteArrayOutputStream
import kotlin.math.roundToInt
import kotlin.math.sqrt

private const val MS_PER_SECOND = 1000L
private const val LEVEL_FULL_SCALE = 6
private const val BYTES_PER_SAMPLE = 2
private const val FLOOR_MIN = 3
private const val FLOOR_PERCENT = 20
private const val VOICE_RATIO = 4
private const val VOICE_MIN = 40
private const val NORMALISE_RMS = 2000.0
private const val NORMALISE_MAX_GAIN = 30.0
private const val PREROLL_FRAME_SAMPLES = 1280

/** Fewer voiced milliseconds than this and the recording is taken as empty: nothing is sent to the speech route. */
const val MIN_VOICED_MS = 300L

enum class EndReason { USER_DONE, USER_CANCEL, WAKE_STOP, CAP, TIMEOUT, SILENCE }

/**
 * A finished recording. [wav] is the audio to send, already scaled when it had voice in it. [rms] is the loudest second of the
 * raw audio, [floor] the noise floor and [threshold] the energy a frame needed to count as voiced, [peak] the largest sample.
 */
class PromptResult(
    val wav: ByteArray,
    val reason: EndReason,
    val durationMs: Long,
    val voicedMs: Long,
    val rms: Int = 0,
    val floor: Int = 0,
    val threshold: Int = 0,
    val peak: Int = 0,
)

/** The noise floor of a recording: the 20th percentile of its frame energies, at least [FLOOR_MIN]. */
fun noiseFloor(energies: List<Int>): Int {
    if (energies.isEmpty()) return FLOOR_MIN
    val sorted = energies.sorted()
    val index = (sorted.size * FLOOR_PERCENT / 100).coerceAtMost(sorted.size - 1)
    return maxOf(FLOOR_MIN, sorted[index])
}

/** The energy a frame needs to count as voiced for a given noise floor. */
fun voiceThreshold(floor: Int): Int = maxOf(VOICE_RATIO * floor, VOICE_MIN)

/**
 * Prompt capture. A tap-started recording runs until the user ends it (a tap, or the wake phrase again), cancels it, or it
 * reaches the cap. Nothing ends it on silence: a pause while thinking never cuts a sentence. Voice is found by level, not by a
 * fixed number: a frame is voiced when it is well above the recording's own noise floor, so a quiet microphone still counts.
 * Time is counted in samples, so it needs no clock.
 *
 * A [timeoutS] above 0 ends it at that many seconds ([EndReason.TIMEOUT]) unless the cap is smaller, which then wins
 * ([EndReason.CAP]). 0 is off.
 *
 * A [silenceEndMs] above 0 (an untapped capture) ends it once speech started and the voice fell silent for that long
 * ([EndReason.SILENCE]). The speech threshold is frozen when the speech starts, so a long loud passage does not drift the floor.
 */
class PromptRecorder(private val capS: Int, private val timeoutS: Int = 0, private val silenceEndMs: Long = 0L) {
    private val pcm = ByteArrayOutputStream()
    private val energies = ArrayList<Int>()
    private val lengths = ArrayList<Int>()
    private var samples = 0L
    private var pcmSamples = 0L
    private var finished = false
    private var speechThreshold: Int? = null
    private var silentSamples = 0L

    val elapsedMs: Long get() = samples * MS_PER_SECOND / SAMPLE_RATE

    /** The second at which this recording ends by itself: the timeout when it is on and smaller than the cap, else the cap. */
    val limitS: Int get() = if (timeoutS in 1 until capS) timeoutS else capS

    /** The last frame's loudness against the current threshold, from 0 to 1, for a live meter. */
    var level = 0f
        private set

    /** Audio from before the recording's start (a wake word's pre-roll): kept in the recording, not counted in its length or cap. */
    fun preroll(audio: ShortArray) {
        if (finished) return
        var offset = 0
        while (offset < audio.size) {
            val count = minOf(PREROLL_FRAME_SAMPLES, audio.size - offset)
            write(audio.copyOfRange(offset, offset + count), count)
            offset += count
        }
    }

    fun processFrame(frame: ShortArray, count: Int = frame.size): PromptResult? {
        if (finished) return null
        val energy = write(frame, count)
        val threshold = voiceThreshold(noiseFloor(energies))
        level = (energy.toFloat() / (threshold * LEVEL_FULL_SCALE)).coerceIn(0f, 1f)
        samples += count
        if (silenceEndMs > 0) {
            val frozen = speechThreshold ?: threshold.takeIf { energy >= it }?.also { speechThreshold = it }
            if (frozen != null) {
                silentSamples = if (energy >= frozen) 0 else silentSamples + count
                if (silentSamples * MS_PER_SECOND >= silenceEndMs * SAMPLE_RATE) return finish(EndReason.SILENCE)
            }
        }
        if (elapsedMs >= limitS * MS_PER_SECOND) return finish(if (limitS == capS) EndReason.CAP else EndReason.TIMEOUT)
        return null
    }

    private fun write(frame: ShortArray, count: Int): Int {
        var sumSquares = 0L
        for (i in 0 until count) {
            val v = frame[i].toLong()
            sumSquares += v * v
            pcm.write(frame[i].toInt() and 0xFF)
            pcm.write(frame[i].toInt() shr 8 and 0xFF)
        }
        val energy = if (count > 0) sqrt(sumSquares.toDouble() / count).toInt() else 0
        energies += energy
        lengths += count
        pcmSamples += count
        return energy
    }

    /** Drops the last [ms] of audio (the wake phrase that ended the recording must not be sent). */
    fun trimTail(ms: Long) {
        val dropped = (ms * SAMPLE_RATE / MS_PER_SECOND).coerceAtMost(pcmSamples)
        val keep = ((pcmSamples - dropped) * BYTES_PER_SAMPLE).toInt()
        val bytes = pcm.toByteArray().copyOf(keep)
        pcm.reset()
        pcm.write(bytes)
        var drop = dropped
        while (drop > 0 && lengths.isNotEmpty()) {
            val last = lengths.last()
            if (last <= drop) {
                drop -= last
                lengths.removeAt(lengths.size - 1)
                energies.removeAt(energies.size - 1)
            } else {
                lengths[lengths.size - 1] = (last - drop).toInt()
                drop = 0
            }
        }
        pcmSamples -= dropped
        samples = (samples - dropped).coerceAtLeast(0)
    }

    fun finish(reason: EndReason): PromptResult {
        finished = true
        val raw = decode(pcm.toByteArray())
        val floor = noiseFloor(energies)
        val threshold = voiceThreshold(floor)
        var voicedSamples = 0L
        for (i in energies.indices) if (energies[i] >= threshold) voicedSamples += lengths[i]
        val voicedMs = voicedSamples * MS_PER_SECOND / SAMPLE_RATE
        val loudest = loudestSecondRms(raw)
        val gain = if (voicedSamples > 0 && loudest > 0) (NORMALISE_RMS / loudest).coerceIn(1.0, NORMALISE_MAX_GAIN) else 1.0
        val sent = if (gain > 1.0) scale(raw, gain) else raw
        return PromptResult(
            wav = wavOf(encode(sent)),
            reason = reason,
            durationMs = elapsedMs,
            voicedMs = voicedMs,
            rms = loudest,
            floor = floor,
            threshold = threshold,
            peak = raw.maxOfOrNull { kotlin.math.abs(it.toInt()) } ?: 0,
        )
    }

    private fun decode(bytes: ByteArray): ShortArray = ShortArray(bytes.size / BYTES_PER_SAMPLE) { i ->
        ((bytes[2 * i].toInt() and 0xFF) or (bytes[2 * i + 1].toInt() shl 8)).toShort()
    }

    private fun encode(audio: ShortArray): ByteArray {
        val out = ByteArray(audio.size * BYTES_PER_SAMPLE)
        for (i in audio.indices) {
            out[2 * i] = (audio[i].toInt() and 0xFF).toByte()
            out[2 * i + 1] = (audio[i].toInt() shr 8 and 0xFF).toByte()
        }
        return out
    }

    private fun scale(audio: ShortArray, gain: Double): ShortArray = ShortArray(audio.size) { i ->
        (audio[i] * gain).roundToInt().coerceIn(Short.MIN_VALUE.toInt(), Short.MAX_VALUE.toInt()).toShort()
    }

    private fun loudestSecondRms(audio: ShortArray): Int {
        var loudest = 0
        var start = 0
        while (start < audio.size) {
            val end = minOf(audio.size, start + SAMPLE_RATE)
            var sumSquares = 0.0
            for (i in start until end) sumSquares += audio[i].toDouble() * audio[i]
            loudest = maxOf(loudest, sqrt(sumSquares / (end - start)).toInt())
            start = end
        }
        return loudest
    }
}
