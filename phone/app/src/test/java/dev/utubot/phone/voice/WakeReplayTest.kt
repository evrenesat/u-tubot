package dev.utubot.phone.voice

import org.junit.After
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Test
import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder
import kotlin.math.roundToInt
import kotlin.math.sqrt

private const val SAMPLE_RATE_HZ = 16_000
private const val LEAD_SECONDS = 3.0
private const val TAIL_SECONDS = 3.0
private const val SLOT_SECONDS = 3.0
private const val RMS_WINDOW_STEP = 160
private const val MULTIPLIER_X16 = 16
private const val PRIVATE_MIN_HITS = 12
private const val PRIVATE_LEAD_SECONDS = 2.5
private const val PRIVATE_TAIL_SECONDS = 1.0
private const val PRIVATE_SEGMENT_GAP_WINDOWS = 10
private const val PRIVATE_SEGMENT_MIN_WINDOWS = 5
private const val PRIVATE_SEGMENT_THRESHOLD = 0.2
private const val PHRASE_RMS_PEAK_170 = 170.0
private const val PHRASE_RMS_PEAK_120 = 120.0
private const val FLOOR_RMS_QUIET = 7.0
private const val FLOOR_RMS_SOFT = 30.0
private const val PCM_MIN_VALUE = -32768
private const val PCM_MAX_VALUE = 32767
private const val WAV_HEADER_BYTES = 12
private const val WAV_CHUNK_HEADER_BYTES = 8

private val GAINS = listOf(0.5f, 1f, 4f)
private val SENSITIVITIES = listOf(Sensitivity.Low, Sensitivity.Medium, Sensitivity.High)
private val PREMULTIPLIED = listOf(false, true)

/**
 * The real detector on the real models, fed with offline replays: the phrase at a quiet microphone level over a
 * room floor, every input gain and every sensitivity. Noise and other speech must never trigger.
 */
class WakeReplayTest {
    private val detectors = HashMap<Pair<Sensitivity, Float>, OpenWakeWordDetector>()

    @After
    fun closeDetectors() {
        detectors.values.forEach { it.close() }
    }

    @Test
    fun thePhraseTriggersOnceOnAQuietMicrophoneAtEveryGainAndSensitivity() {
        val failures = mutableListOf<String>()
        for (clip in listOf("hey_jarvis.wav", "hey_jarvis_slow.wav")) {
            val phrase = wavPcm(resource("wakeword/$clip"))
            for (peak in listOf(PHRASE_RMS_PEAK_170, PHRASE_RMS_PEAK_120)) {
                for (floorRms in listOf(FLOOR_RMS_QUIET, FLOOR_RMS_SOFT)) {
                    val scaled = scaledToPeakRms(phrase, peak)
                    val samples = withPhraseAt(floor(LEAD_SECONDS + phrase.size / SAMPLE_RATE_HZ.toDouble() + TAIL_SECONDS, floorRms), scaled, LEAD_SECONDS)
                    failures += triggerFailures("$clip peak $peak floor $floorRms", samples, expected = 1)
                }
            }
        }
        assertTrue(failures.joinToString("\n"), failures.isEmpty())
    }

    @Test
    fun otherSpeechLookalikeAndNoiseNeverTrigger() {
        val failures = mutableListOf<String>()
        for (clip in listOf("other_speech.wav", "lookalike.wav", "noise.wav")) {
            failures += triggerFailures(clip, wavPcm(resource("wakeword/$clip")), expected = 0)
        }
        assertTrue(failures.joinToString("\n"), failures.isEmpty())
    }

    @Test
    fun tenPhrasesThreeSecondsApartTriggerTen() {
        val failures = mutableListOf<String>()
        val phrase = wavPcm(resource("wakeword/hey_jarvis.wav"))
        for (peak in listOf(PHRASE_RMS_PEAK_170, PHRASE_RMS_PEAK_120)) {
            val scaled = scaledToPeakRms(phrase, peak)
            val total = LEAD_SECONDS + 10 * SLOT_SECONDS
            val samples = floor(total, FLOOR_RMS_SOFT)
            repeat(10) { index -> addAt(samples, scaled, ((LEAD_SECONDS + index * SLOT_SECONDS) * SAMPLE_RATE_HZ).roundToInt()) }
            failures += triggerFailures("ten phrases peak $peak", samples, expected = 10)
        }
        assertTrue(failures.joinToString("\n"), failures.isEmpty())
    }

    @Test
    fun aPhraseStartingTwoHundredMillisecondsAfterAResetTriggersOnce() {
        val failures = mutableListOf<String>()
        val phrase = scaledToPeakRms(wavPcm(resource("wakeword/hey_jarvis.wav")), PHRASE_RMS_PEAK_170)
        for (sensitivity in SENSITIVITIES) {
            for (gain in GAINS) {
                for (premultiplied in PREMULTIPLIED) {
                    val detector = detectorFor(sensitivity, gain)
                    val before = floor(LEAD_SECONDS, FLOOR_RMS_SOFT)
                    val after = floor(0.2 + phrase.size / SAMPLE_RATE_HZ.toDouble() + TAIL_SECONDS, FLOOR_RMS_SOFT)
                    addAt(after, phrase, (0.2 * SAMPLE_RATE_HZ).roundToInt())
                    feed(detector, before, premultiplied)
                    detector.reset()
                    val count = feed(detector, after, premultiplied)
                    if (count != 1) failures += "reset case $sensitivity gain $gain x16 $premultiplied: $count triggers"
                }
            }
        }
        assertTrue(failures.joinToString("\n"), failures.isEmpty())
    }

    @Test
    fun realUtterancesOfTheOwnerTriggerAtLeastTwelveOfThirteen() {
        val dir = System.getProperty("wakeword.private")
        assumeTrue(
            "skipped: set -Dwakeword.private=<dir with Heyjarvis.wav> to run the owner's recordings (never committed)",
            dir != null && File(dir, "Heyjarvis.wav").isFile,
        )
        val samples = wavPcm(File(dir, "Heyjarvis.wav").readBytes())
        val segments = utteranceSegments(samples)
        val detector = detectorFor(Sensitivity.Medium, 1f)
        val hits = segments.count { (start, end) ->
            detector.coldReset()
            val from = maxOf(0, start - (PRIVATE_LEAD_SECONDS * SAMPLE_RATE_HZ).toInt())
            val to = minOf(samples.size, end + (PRIVATE_TAIL_SECONDS * SAMPLE_RATE_HZ).toInt())
            feed(detector, samples.copyOfRange(from, to), premultiplied = false) > 0
        }
        assertTrue("$hits of ${segments.size} utterances triggered", hits >= PRIVATE_MIN_HITS)
    }

    private fun detectorFor(sensitivity: Sensitivity, gain: Float): OpenWakeWordDetector =
        detectors.getOrPut(sensitivity to gain) {
            WakeWordFixtures.detector(sensitivity).also { it.gain = gain }
        }.also {
            it.sensitivity = sensitivity
            it.coldReset()
        }

    private fun triggerFailures(name: String, samples: ShortArray, expected: Int): List<String> {
        val failures = mutableListOf<String>()
        for (sensitivity in SENSITIVITIES) {
            for (gain in GAINS) {
                for (premultiplied in PREMULTIPLIED) {
                    val detector = detectorFor(sensitivity, gain)
                    val count = feed(detector, samples, premultiplied)
                    if (count != expected) failures += "$name $sensitivity gain $gain x16 $premultiplied: $count triggers, expected $expected"
                }
            }
        }
        return failures
    }

    private fun feed(detector: OpenWakeWordDetector, samples: ShortArray, premultiplied: Boolean): Int {
        val input = if (premultiplied) ShortArray(samples.size) { clamp(samples[it] * MULTIPLIER_X16) } else samples
        val frame = ShortArray(CHUNK_SAMPLES)
        var triggers = 0
        var at = 0
        while (at < input.size) {
            val n = minOf(CHUNK_SAMPLES, input.size - at)
            frame.fill(0)
            System.arraycopy(input, at, frame, 0, n)
            if (detector.detect(frame) != null) triggers++
            at += n
        }
        return triggers
    }

    private fun floor(seconds: Double, rmsTarget: Double): ShortArray {
        val noise = wavPcm(resource("voice/room-noise.wav"))
        val factor = rmsTarget / rms(noise, 0, noise.size)
        val count = (seconds * SAMPLE_RATE_HZ).roundToInt()
        return ShortArray(count) { clamp(noise[it % noise.size] * factor) }
    }

    private fun withPhraseAt(base: ShortArray, phrase: ShortArray, seconds: Double): ShortArray {
        addAt(base, phrase, (seconds * SAMPLE_RATE_HZ).roundToInt())
        return base
    }

    private fun addAt(base: ShortArray, phrase: ShortArray, at: Int) {
        for (i in phrase.indices) {
            val target = at + i
            if (target >= base.size) break
            base[target] = (base[target] + phrase[i]).coerceIn(PCM_MIN_VALUE, PCM_MAX_VALUE).toShort()
        }
    }

    private fun scaledToPeakRms(samples: ShortArray, target: Double): ShortArray {
        val factor = target / peakRms(samples)
        return ShortArray(samples.size) { clamp(samples[it] * factor) }
    }

    private fun peakRms(samples: ShortArray): Double {
        var best = 0.0
        var start = 0
        while (start + CHUNK_SAMPLES <= samples.size) {
            best = maxOf(best, rms(samples, start, start + CHUNK_SAMPLES))
            start += RMS_WINDOW_STEP
        }
        return best
    }

    private fun utteranceSegments(samples: ShortArray): List<Pair<Int, Int>> {
        val windows = mutableListOf<Double>()
        var start = 0
        while (start + CHUNK_SAMPLES <= samples.size) {
            windows += rms(samples, start, start + CHUNK_SAMPLES)
            start += CHUNK_SAMPLES
        }
        val threshold = (windows.maxOrNull() ?: 0.0) * PRIVATE_SEGMENT_THRESHOLD
        val segments = mutableListOf<Pair<Int, Int>>()
        var open = -1
        var quiet = 0
        for ((index, level) in windows.withIndex()) {
            if (level >= threshold) {
                if (open < 0) open = index
                quiet = 0
            } else if (open >= 0 && ++quiet > PRIVATE_SEGMENT_GAP_WINDOWS) {
                val end = index - quiet
                if (end - open + 1 >= PRIVATE_SEGMENT_MIN_WINDOWS) segments += open * CHUNK_SAMPLES to (end + 1) * CHUNK_SAMPLES
                open = -1
                quiet = 0
            }
        }
        if (open >= 0) segments += open * CHUNK_SAMPLES to windows.size * CHUNK_SAMPLES
        return segments
    }

    private fun rms(samples: ShortArray, from: Int, to: Int): Double {
        if (to <= from) return 0.0
        var sum = 0.0
        for (i in from until to) sum += samples[i].toDouble() * samples[i]
        return sqrt(sum / (to - from))
    }

    private fun clamp(value: Double): Short = value.roundToInt().coerceIn(PCM_MIN_VALUE, PCM_MAX_VALUE).toShort()

    private fun clamp(value: Int): Short = value.coerceIn(PCM_MIN_VALUE, PCM_MAX_VALUE).toShort()

    private fun resource(name: String): ByteArray =
        (WakeReplayTest::class.java.classLoader.getResource(name) ?: error("missing test resource $name")).readBytes()

    private fun wavPcm(bytes: ByteArray): ShortArray {
        val buffer = ByteBuffer.wrap(bytes).order(ByteOrder.LITTLE_ENDIAN)
        var at = WAV_HEADER_BYTES
        while (String(bytes, at, 4) != "data") at += WAV_CHUNK_HEADER_BYTES + buffer.getInt(at + 4)
        val size = buffer.getInt(at + 4)
        buffer.position(at + WAV_CHUNK_HEADER_BYTES)
        return ShortArray(size / 2) { buffer.short }
    }
}
