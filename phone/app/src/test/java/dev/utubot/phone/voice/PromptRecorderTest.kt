package dev.utubot.phone.voice

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

internal val REC_LOUD = ShortArray(TEST_FRAME_SAMPLES) { 3000 }
internal val REC_QUIET = ShortArray(TEST_FRAME_SAMPLES)

/**
 * The explicit prompt recorder: a recording runs until the user ends it (a tap), cancels it, or it reaches the cap. Nothing ends
 * it on silence, so a pause while thinking never cuts a sentence. Energy only feeds the level meter and the voiced count.
 */
class PromptRecorderTest {

    @Test
    fun aSilenceInTheMiddleNeverEndsAnExplicitRecording() {
        val rec = PromptRecorder(capS = 60)
        repeat(10) { assertNull(rec.processFrame(REC_LOUD)) }
        // About five seconds of silence in the middle: no energy gate, no silence end, no timeout.
        repeat(5 * 16_000 / TEST_FRAME_SAMPLES) { assertNull("a 5 s silence is not an end", rec.processFrame(REC_QUIET)) }
        repeat(10) { assertNull(rec.processFrame(REC_LOUD)) }
        val result = rec.finish(EndReason.USER_DONE)
        assertEquals(EndReason.USER_DONE, result.reason)
        assertTrue("the silence stays in the audio", result.durationMs > 5_000)
    }

    @Test
    fun aTapEndsItAndKeepsEverythingRecorded() {
        val rec = PromptRecorder(capS = 60)
        repeat(30) { rec.processFrame(REC_LOUD) }
        val result = rec.finish(EndReason.USER_DONE)
        assertEquals(EndReason.USER_DONE, result.reason)
        assertEquals(EndReason.USER_DONE, result.reason)
        // 30 frames of 512 samples at 16 kHz, no clock needed: time is counted in samples.
        assertEquals(30 * TEST_FRAME_SAMPLES * 1000L / 16_000, result.durationMs)
        assertEquals("RIFF", String(result.wav, 0, 4))
        assertTrue(result.wav.size > 44)
    }

    @Test
    fun theCapEndsItWithoutAnyEnergyOrSilence() {
        val rec = PromptRecorder(capS = 2)
        var end: PromptResult? = null
        // Silence only: it would never end on energy, but the cap does.
        repeat(100) { if (end == null) end = rec.processFrame(REC_QUIET) }
        val finished = end!!
        assertEquals(EndReason.CAP, finished.reason)
        assertEquals(0L, finished.voicedMs)
        assertTrue("the cap ends it at or just past 2 s", finished.durationMs >= 2_000)
        assertTrue("no more than one frame over the cap", finished.durationMs < 2_000 + TEST_FRAME_SAMPLES * 1000 / 16_000)
    }

    @Test
    fun onlyTheVoicedSamplesAreCountedAsHeard() {
        val rec = PromptRecorder(capS = 60)
        repeat(10) { rec.processFrame(REC_LOUD) }
        repeat(10) { rec.processFrame(REC_QUIET) }
        val result = rec.finish(EndReason.USER_DONE)
        // Only the ten loud frames count, not the ten quiet ones.
        assertEquals(10 * TEST_FRAME_SAMPLES * 1000L / 16_000, result.voicedMs)
        assertTrue("ten loud frames is well over the empty threshold", result.voicedMs >= MIN_VOICED_MS)
    }

    @Test
    fun anAlmostEmptyRecordingIsUnderTheVoicedThreshold() {
        val rec = PromptRecorder(capS = 60)
        // A single quiet frame leaves the voiced count at zero: the loop refuses it as "I didn't hear anything".
        rec.processFrame(REC_QUIET)
        val result = rec.finish(EndReason.USER_DONE)
        assertEquals(0L, result.voicedMs)
        assertTrue("too little voice to send", result.voicedMs < MIN_VOICED_MS)
    }

    @Test
    fun theLevelTracksTheLastFramesLoudnessFromZeroToOne() {
        val rec = PromptRecorder(capS = 60)
        assertEquals(0f, rec.level, 0f)
        rec.processFrame(REC_QUIET)
        assertEquals(0f, rec.level, 0f)
        rec.processFrame(REC_LOUD)
        assertTrue("loud energy saturates the meter at 1", rec.level >= 1f)
        rec.processFrame(REC_QUIET)
        assertEquals(0f, rec.level, 0f)
    }

    @Test
    fun theWakePhraseTailIsDroppedSoItIsNotSent() {
        val rec = PromptRecorder(capS = 60)
        repeat(100) { rec.processFrame(REC_LOUD) }
        rec.trimTail(WAKE_PHRASE_TRIM_MS)
        val result = rec.finish(EndReason.WAKE_STOP)
        val dropSamples = WAKE_PHRASE_TRIM_MS.toInt() * 16_000 / 1_000
        val expectedSamples = 100 * TEST_FRAME_SAMPLES - dropSamples
        assertEquals("every frame minus the last 1.5 s", 44 + 2 * expectedSamples, result.wav.size)
        assertEquals("the voiced count drops with the tail", expectedSamples * 1000L / 16_000, result.durationMs)
    }

    @Test
    fun finishingTwiceStopsTheRecorder() {
        val rec = PromptRecorder(capS = 60)
        repeat(5) { rec.processFrame(REC_LOUD) }
        rec.finish(EndReason.USER_DONE)
        assertNull("a finished recorder takes no more frames", rec.processFrame(REC_LOUD))
    }

    @Test
    fun aTimeoutEndsAnExplicitRecordingAtItsLimit() {
        val rec = PromptRecorder(capS = 60, timeoutS = 2)
        var end: PromptResult? = null
        repeat(100) { if (end == null) end = rec.processFrame(REC_QUIET) }
        assertEquals(EndReason.TIMEOUT, end!!.reason)
        assertTrue("the timeout ends it at or just past 2 s", end!!.durationMs >= 2_000)
        assertTrue("no more than one frame over the timeout", end!!.durationMs < 2_000 + TEST_FRAME_SAMPLES * 1000 / 16_000)
    }

    @Test
    fun zeroIsOffAndNeverEnds() {
        val rec = PromptRecorder(capS = 240, timeoutS = 0)
        assertEquals(240, rec.limitS)
        repeat(16_000 * 30 / TEST_FRAME_SAMPLES) { assertNull(rec.processFrame(REC_QUIET)) }
        assertEquals(EndReason.USER_DONE, rec.finish(EndReason.USER_DONE).reason)
    }

    @Test
    fun theCapWinsWhenItIsSmallerThanTheTimeout() {
        val rec = PromptRecorder(capS = 2, timeoutS = 30)
        assertEquals(2, rec.limitS)
        var end: PromptResult? = null
        repeat(100) { if (end == null) end = rec.processFrame(REC_QUIET) }
        assertEquals(EndReason.CAP, end!!.reason)
    }

    @Test
    fun aTimeoutEqualToTheCapIsReportedAsTheCap() {
        val rec = PromptRecorder(capS = 2, timeoutS = 2)
        var end: PromptResult? = null
        repeat(100) { if (end == null) end = rec.processFrame(REC_QUIET) }
        assertEquals(EndReason.CAP, end!!.reason)
    }
}
