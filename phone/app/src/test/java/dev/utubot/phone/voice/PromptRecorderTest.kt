package dev.utubot.phone.voice

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** The recorder with a fake speech model: the probability is set per test, the frame's loudness is what the energy gate sees. */
class PromptRecorderTest {
    private val frameMs = TEST_FRAME_SAMPLES * 1000L / 16_000

    /** Returns [value] for every chunk, or [sequence] in order when given. */
    private class FakeSpeech(private val value: Float = 0f, private val sequence: List<Float>? = null) : SpeechProbability {
        var calls = 0
        override fun probability(chunk: FloatArray): Float {
            val v = sequence?.getOrElse(calls) { sequence.last() } ?: value
            calls++
            return v
        }
    }

    private fun speechLike(amplitude: Int) = ShortArray(TEST_FRAME_SAMPLES) { if (it % 2 == 0) amplitude.toShort() else (-amplitude).toShort() }

    /** Frames until the recorder ends, up to [max] frames. */
    private fun feed(rec: PromptRecorder, frame: ShortArray, max: Int): PromptResult? {
        repeat(max) { rec.processFrame(frame)?.let { return it } }
        return null
    }

    @Test
    fun softSpeechWithHighProbabilityKeepsRecording() {
        val soft = speechLike(60)
        val rec = PromptRecorder(timeoutS = 10, silenceEndMs = 1000, speech = FakeSpeech(0.9f))
        assertNull(feed(rec, soft, 60))
        assertTrue(rec.neural)
        assertNull(rec.processFrame(soft))
    }

    @Test
    fun tvLikeSoundWithLowProbabilityDoesNotStartARecording() {
        val tv = speechLike(12_000)
        val rec = PromptRecorder(timeoutS = 3, silenceEndMs = 1000, speech = FakeSpeech(0.1f))
        val end = feed(rec, tv, 200)
        assertEquals(EndReason.TIMEOUT, end!!.reason)
        assertTrue("never heard speech, so the no-speech path stops at the timeout", end.durationMs >= 3000)
    }

    @Test
    fun aCoughShorterThanTheOnsetIsIgnored() {
        val speechProbs = List(3) { 0.9f } + List(40) { 0.1f }
        val rec = PromptRecorder(timeoutS = 4, silenceEndMs = 1000, speech = FakeSpeech(sequence = speechProbs))
        val quiet = ShortArray(TEST_FRAME_SAMPLES)
        assertNull(feed(rec, speechLike(9_000), 3))
        val end = feed(rec, quiet, 200)
        assertEquals(EndReason.TIMEOUT, end!!.reason)
    }

    @Test
    fun speechThenSilenceEndsAfterTheConfiguredSilence() {
        val speech = List(60) { 0.9f }
        val rec = PromptRecorder(timeoutS = 30, silenceEndMs = 1500, speech = FakeSpeech(sequence = speech + List(400) { 0.05f }))
        val loud = speechLike(3000)
        assertNull(feed(rec, loud, 60))
        val quiet = ShortArray(TEST_FRAME_SAMPLES)
        val end = feed(rec, quiet, 400)
        assertEquals(EndReason.SILENCE, end!!.reason)
        val silenceMs = end.durationMs - 60 * frameMs
        assertTrue("silence $silenceMs ms, setting 1500", silenceMs in 1500L - frameMs..1500L + frameMs)
    }

    @Test
    fun hysteresisHoldsSpeechBetweenTheThresholds() {
        val between = List(40) { 0.42f }
        val rec = PromptRecorder(timeoutS = 30, silenceEndMs = 1000, speech = FakeSpeech(sequence = List(20) { 0.9f } + between))
        assertNull(feed(rec, speechLike(2000), 60))
        assertNull(feed(rec, ShortArray(TEST_FRAME_SAMPLES), 40))
    }

    @Test
    fun theSilenceSettingIsHonoured() {
        fun endAfterSilence(setting: Long): Long {
            val rec = PromptRecorder(timeoutS = 60, silenceEndMs = setting, speech = FakeSpeech(sequence = List(40) { 0.9f } + List(2000) { 0f }))
            feed(rec, speechLike(3000), 40)
            return feed(rec, ShortArray(TEST_FRAME_SAMPLES), 2000)!!.durationMs
        }
        val short = endAfterSilence(1000)
        val long = endAfterSilence(3000)
        assertTrue("3 s is $long, 1 s is $short", long - short >= 1900)
        assertEquals(1000, clampSilenceEndMs(1000))
        assertEquals(1250, clampSilenceEndMs(1200))
        assertEquals(3000, clampSilenceEndMs(9000))
        assertEquals(DEFAULT_SILENCE_END_MS, clampSilenceEndMs(DEFAULT_SILENCE_END_MS))
    }

    @Test
    fun withoutAModelTheLoudnessGateStillDecides() {
        val rec = PromptRecorder(timeoutS = 30, silenceEndMs = 1000)
        assertFalse(rec.neural)
        assertNull(feed(rec, speechLike(3000), 40))
        assertEquals(EndReason.SILENCE, feed(rec, ShortArray(TEST_FRAME_SAMPLES), 200)!!.reason)
    }

    @Test
    fun theTimeoutCapsARecordingThatNeverEnds() {
        val rec = PromptRecorder(timeoutS = 2, silenceEndMs = 1000, speech = FakeSpeech(0.9f))
        val end = feed(rec, speechLike(3000), 500)
        assertEquals(EndReason.TIMEOUT, end!!.reason)
    }
}
