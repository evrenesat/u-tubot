package dev.utubot.phone.voice

import dev.utubot.phone.audio.SAMPLE_RATE
import dev.utubot.phone.audio.wavOf
import java.io.ByteArrayOutputStream
import kotlin.math.abs
import kotlin.math.sqrt

/** The speech threshold never goes below this energy (room noise on a quiet phone mic stays under it). */
const val MIN_THRESHOLD = 300

/** The speech threshold is the room's quiet-frame energy times this factor, once the floor is measured. */
const val THRESHOLD_FACTOR = 3

/** The speech threshold never goes above this, so a loud start (the cue, the first words) cannot make the prompt deaf. */
const val MAX_THRESHOLD = 2_000

/** The floor is the energy at this percentile of the floor window's frames: the quiet frames, not the median. */
const val FLOOR_PERCENTILE = 20

/** Nothing is measured before this: the cue (a beep and a buzz) plays when the prompt starts and must die down first. */
const val FLOOR_START_MS = 250L

/** The floor window ends here; speech counts only after it. */
const val FLOOR_END_MS = 800L

/** Voiced audio this long in a row starts speech: a click or a cough does not. */
const val CONFIRM_MS = 200L

/** Silence after speech that ends a prompt. It counts only once speech has started. */
const val SILENCE_END_MS = 1_800L

/** No speech at all for this long cancels the prompt quietly. */
const val NO_SPEECH_TIMEOUT_MS = 10_000L

/** Less voiced time (first voiced frame to last voiced frame) than this is not a question: a one-word "stop" is about this long. */
const val MIN_SPEECH_MS = 250L

/** Audio kept from before the speech: the floor window plus the confirm time, so speech at once is not clipped. */
const val PRE_ROLL_MS = FLOOR_END_MS + CONFIRM_MS

/** Shown when a prompt ended without a question (nothing heard, or too short). */
const val NO_SPEECH_HINT = "I didn't hear anything"

private const val MS_PER_SECOND = 1000L
private const val LEVEL_FULL_SCALE = 6

enum class EndReason { USER_DONE, USER_CANCEL, SILENCE, TIMEOUT, NO_SPEECH }

class PromptResult(val wav: ByteArray, val reason: EndReason, val durationMs: Long)

/** The rms of a frame relative to [MIN_THRESHOLD] times the meter's full scale, from 0 to 1 (the page's level meter). */
fun frameLevel(frame: ShortArray, count: Int): Float {
    if (count <= 0) return 0f
    var sumSquares = 0L
    for (i in 0 until count) sumSquares += frame[i].toLong() * frame[i]
    val energy = sqrt(sumSquares.toDouble() / count).toFloat()
    return (energy / (MIN_THRESHOLD * LEVEL_FULL_SCALE)).coerceIn(0f, 1f)
}

/** Peak and rms of the frames since the last [PromptRecorder.takeMeter]. */
data class Meter(val peak: Int, val rms: Int)

private fun msOf(samples: Long) = samples * MS_PER_SECOND / SAMPLE_RATE

/**
 * Prompt capture: an energy VAD with a threshold above the measured noise floor. Speech starts after [CONFIRM_MS] of voiced
 * audio in a row and ends after [SILENCE_END_MS] of silence that follows it; speech whose voiced span is under [MIN_SPEECH_MS]
 * goes back to waiting. A prompt with no speech ([NO_SPEECH_TIMEOUT_MS]) or too little speech ends as [EndReason.NO_SPEECH];
 * [timeoutS] caps the whole prompt. Only [PRE_ROLL_MS] of audio before the speech is kept.
 * Time is counted in samples, so it needs no clock.
 */
class PromptRecorder(private val timeoutS: Int) {
    private val pcm = ByteArrayOutputStream()
    private val preRoll = ArrayDeque<ShortArray>()
    private var preRollSamples = 0
    private val floorEnergies = ArrayList<Int>()
    private var samples = 0L
    private var runStartMs = -1L
    private var firstVoicedMs = 0L
    private var lastVoicedMs = 0L
    private var lastSpeechMs = 0L
    private var speaking = false
    private var floorKnown = false
    private var finished = false
    private var meterPeak = 0
    private var meterSumSquares = 0.0
    private var meterCount = 0L

    val elapsedMs: Long get() = msOf(samples)

    /** Whether speech has started (the prompt is no longer waiting for the user). */
    val speechStarted: Boolean get() = speaking

    /** The energy above which a frame counts as speech; [MIN_THRESHOLD] until the noise floor is known. */
    var threshold = MIN_THRESHOLD
        private set

    /** The last frame's loudness from 0 to 1, for a live meter. */
    var level = 0f
        private set

    fun processFrame(frame: ShortArray, count: Int = frame.size): PromptResult? {
        if (finished) return null
        var sumSquares = 0L
        var peak = 0
        for (i in 0 until count) {
            sumSquares += frame[i].toLong() * frame[i]
            peak = maxOf(peak, abs(frame[i].toInt()))
        }
        val energy = if (count > 0) sqrt(sumSquares.toDouble() / count).toInt() else 0
        meterPeak = maxOf(meterPeak, peak)
        meterSumSquares += sumSquares.toDouble()
        meterCount += count
        level = (energy.toFloat() / (threshold * LEVEL_FULL_SCALE)).coerceIn(0f, 1f)
        val startMs = msOf(samples)
        val now = msOf(samples + count)
        if (!floorKnown) {
            if (startMs >= FLOOR_START_MS) floorEnergies += energy
            if (now >= FLOOR_END_MS) {
                threshold = floorThreshold()
                floorKnown = true
            }
        } else if (energy > threshold) {
            if (runStartMs < 0) runStartMs = startMs
            lastVoicedMs = now
            lastSpeechMs = now
            if (!speaking && now - runStartMs >= CONFIRM_MS) startSpeech()
        } else {
            runStartMs = -1
        }
        if (speaking && now - lastSpeechMs > SILENCE_END_MS) {
            if (lastVoicedMs - firstVoicedMs >= MIN_SPEECH_MS) return finish(EndReason.SILENCE)
            dropSpeech()
        }
        if (speaking) {
            append(frame, count)
        } else {
            keepPreRoll(frame, count)
            if (now >= NO_SPEECH_TIMEOUT_MS) return finish(EndReason.NO_SPEECH)
        }
        samples += count
        if (elapsedMs >= timeoutS * MS_PER_SECOND) return finish(EndReason.TIMEOUT)
        return null
    }

    /** Peak and rms since the last call (the loop logs them once a second). */
    fun takeMeter(): Meter {
        val rms = if (meterCount > 0) sqrt(meterSumSquares / meterCount).toInt() else 0
        val meter = Meter(meterPeak, rms)
        meterPeak = 0
        meterSumSquares = 0.0
        meterCount = 0
        return meter
    }

    fun finish(reason: EndReason): PromptResult {
        finished = true
        val spokenMs = if (speaking) lastVoicedMs - firstVoicedMs else 0L
        val noSpeech = reason == EndReason.NO_SPEECH || (reason != EndReason.USER_CANCEL && spokenMs < MIN_SPEECH_MS)
        if (noSpeech) return PromptResult(ByteArray(0), EndReason.NO_SPEECH, elapsedMs)
        return PromptResult(wavOf(pcm.toByteArray()), reason, elapsedMs)
    }

    private fun floorThreshold(): Int {
        if (floorEnergies.isEmpty()) return MIN_THRESHOLD
        val sorted = floorEnergies.sorted()
        val quiet = sorted[sorted.size * FLOOR_PERCENTILE / 100]
        return (quiet * THRESHOLD_FACTOR).coerceIn(MIN_THRESHOLD, MAX_THRESHOLD)
    }

    private fun startSpeech() {
        speaking = true
        firstVoicedMs = runStartMs
        for (frame in preRoll) append(frame, frame.size)
        preRoll.clear()
        preRollSamples = 0
    }

    private fun dropSpeech() {
        speaking = false
        pcm.reset()
        runStartMs = -1
    }

    private fun append(frame: ShortArray, count: Int) {
        for (i in 0 until count) {
            pcm.write(frame[i].toInt() and 0xFF)
            pcm.write(frame[i].toInt() shr 8 and 0xFF)
        }
    }

    private fun keepPreRoll(frame: ShortArray, count: Int) {
        val limit = (PRE_ROLL_MS * SAMPLE_RATE / MS_PER_SECOND).toInt()
        preRoll.addLast(frame.copyOf(count))
        preRollSamples += count
        while (preRollSamples - preRoll.first().size >= limit) preRollSamples -= preRoll.removeFirst().size
    }
}
