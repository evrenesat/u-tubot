package dev.utubot.phone.voice

import dev.utubot.phone.audio.WAV_HEADER_BYTES
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import kotlin.math.PI
import kotlin.math.sin

/**
 * openWakeWord takes int16-scale float32 (not divided by 32768). These tests feed a sine of a known amplitude through
 * the chunker and check the float values are the PCM16 values, times the gain, clamped to the PCM16 range.
 */
class WakeInputTest {
    private val amplitude = 1000.0

    private fun sine(samples: Int): ShortArray = ShortArray(samples) { i ->
        Math.round(amplitude * sin(2 * PI * 440.0 * i / 16_000.0)).toInt().toShort()
    }

    private fun chunksOf(gain: Float, pcm: ShortArray): List<FloatArray> {
        val chunker = AudioChunker()
        chunker.gain = gain
        val out = mutableListOf<FloatArray>()
        var at = 0
        while (at < pcm.size) {
            val n = minOf(TEST_FRAME_SAMPLES, pcm.size - at)
            chunker.push(pcm.copyOfRange(at, at + n)) { chunk, _ -> out += chunk.copyOf() }
            at += n
        }
        return out
    }

    @Test
    fun aSineOfKnownAmplitudeReachesTheModelAsItsInt16Values() {
        val pcm = sine(CHUNK_SAMPLES * 2)
        val chunks = chunksOf(1f, pcm)
        val peak = chunks[0].maxOf { Math.abs(it) }
        assertEquals("the peak is the int16 peak of the sine, about 1000, not 0.03", pcm.take(CHUNK_SAMPLES).maxOf { Math.abs(it.toInt()) }.toFloat(), peak, 0f)
        assertTrue("the sine reaches ${amplitude} on the int16 scale: $peak", peak > 990f && peak <= amplitude.toFloat() + 1f)
        assertEquals("the float is exactly the sample", pcm[CHUNK_SAMPLES - 1].toFloat(), chunks[0].last(), 0f)
        assertEquals(pcm[CHUNK_SAMPLES].toFloat(), chunks[1][CONTEXT_SAMPLES], 0f)
    }

    @Test
    fun theGainScalesTheSineLinearly() {
        val pcm = sine(CHUNK_SAMPLES)
        val unity = chunksOf(1f, pcm)[0]
        val doubled = chunksOf(2f, pcm)[0]
        for (i in unity.indices) assertEquals(unity[i] * 2, doubled[i], 0f)
        assertEquals(2000f, doubled.maxOf { Math.abs(it) }, 1f)
    }

    @Test
    fun theGainIsClampedToTheInt16Range() {
        val pcm = ShortArray(CHUNK_SAMPLES) { 20_000 }
        val loud = chunksOf(4f, pcm)[0]
        assertEquals(32767f, loud[0], 0f)
        val quiet = ShortArray(CHUNK_SAMPLES) { -20_000 }
        assertEquals(-32768f, chunksOf(4f, quiet)[0][0], 0f)
    }

    @Test
    fun theDefaultGainLeavesTheSamplesAlone() {
        assertEquals(1f, DEFAULT_INPUT_GAIN, 0f)
        val pcm = sine(CHUNK_SAMPLES)
        val chunk = chunksOf(DEFAULT_INPUT_GAIN, pcm)[0]
        assertEquals(pcm[5].toFloat(), chunk[5], 0f)
    }

    @Test
    fun aGainOfTheDetectorReachesTheScorerThreeTimesLarger() {
        val scorer = ScriptedScorer(ArrayDeque(listOf(0f)))
        val detector = OpenWakeWordDetector(scorer, WakeWordFixtures.meta)
        detector.gain = 3f
        assertEquals(3f, detector.gain, 0f)
        val pcm = sine(CHUNK_SAMPLES)
        detector.detect(pcm)
        val chunk = scorer.seen.single()
        for (i in 0 until CHUNK_SAMPLES) assertEquals(pcm[i] * 3f, chunk[i], 0f)
        detector.close()
    }

    @Test
    fun theDetectorGainLeavesTheCapturedFrameAndTheRecorderRaw() {
        val scorer = ScriptedScorer(ArrayDeque(listOf(0f)))
        val detector = OpenWakeWordDetector(scorer, WakeWordFixtures.meta)
        detector.gain = 4f
        val pcm = sine(CHUNK_SAMPLES)
        val frame = pcm.copyOf()
        val recorder = PromptRecorder(timeoutS = 5)
        detector.feed(frame)
        recorder.processFrame(frame)
        assertTrue("the gain reaches the scorer, four times larger", scorer.seen.single()[5] == pcm[5] * 4f)
        assertTrue("the frame the recorder and the upload read stays raw", frame.contentEquals(pcm))
        val wav = recorder.finish(EndReason.USER_DONE).wav
        for (i in 0 until CHUNK_SAMPLES) {
            val at = WAV_HEADER_BYTES + 2 * i
            assertEquals(pcm[i], ((wav[at].toInt() and 0xFF) or (wav[at + 1].toInt() shl 8)).toShort())
        }
        detector.close()
    }
}
