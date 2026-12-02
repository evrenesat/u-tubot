package dev.utubot.phone.voice

import dev.utubot.phone.audio.SAMPLE_RATE
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

private fun frame(level: Short) = ShortArray(CAPTURE_SAMPLES) { level }

private const val FRAME_MS = CAPTURE_SAMPLES * 1000L / SAMPLE_RATE

/** The frames the floor window covers: production frames are [FRAME_MS] (80 ms). */
private val FLOOR_FRAMES = (FLOOR_END_MS / FRAME_MS).toInt()

private fun PromptRecorder.feed(frames: Int, level: Short): PromptResult? {
    var end: PromptResult? = null
    repeat(frames) { if (end == null) end = processFrame(frame(level)) }
    return end
}

private fun PromptRecorder.lead(level: Short = 0) {
    repeat(FLOOR_FRAMES) { processFrame(frame(level)) }
}

private fun PromptRecorder.untilSilenceEnds(): PromptResult {
    var end: PromptResult? = null
    var silent = 0
    while (end == null) {
        end = processFrame(frame(0))
        silent++
        assertTrue("the prompt must end", silent < 200)
    }
    return end
}

private fun pcmOf(wav: ByteArray): ShortArray {
    val pcm = wav.copyOfRange(44, wav.size)
    return ShortArray(pcm.size / 2) { ((pcm[2 * it + 1].toInt() shl 8) or (pcm[2 * it].toInt() and 0xFF)).toShort() }
}

class PromptRecorderTest {
    @Test
    fun productionFramesAreEightyMillisecondsAndTheFloorWindowIsMeasuredOverThem() {
        assertEquals(80L, FRAME_MS)
        assertEquals(10, FLOOR_FRAMES)
    }

    @Test
    fun theThresholdFollowsTheRoomsNoiseFloor() {
        val quiet = PromptRecorder(timeoutS = 30)
        quiet.lead(0)
        assertEquals(MIN_THRESHOLD, quiet.threshold)

        val noisy = PromptRecorder(timeoutS = 30)
        noisy.lead(400)
        assertEquals(400 * THRESHOLD_FACTOR, noisy.threshold)
    }

    @Test
    fun theThresholdIsCappedSoALoudStartCannotMakeThePromptDeaf() {
        val rec = PromptRecorder(timeoutS = 30)
        rec.lead(1000)
        assertEquals(MAX_THRESHOLD, rec.threshold)
    }

    @Test
    fun theFloorIsTakenFromTheQuietFramesNotTheMedian() {
        val rec = PromptRecorder(timeoutS = 30)
        val loudAt = setOf(5, 6, 7, 8)
        repeat(FLOOR_FRAMES) { i -> rec.processFrame(frame(if (i in loudAt) 1000 else 0)) }
        assertEquals("the median would be 1000 here, the quiet frames give the floor", MIN_THRESHOLD, rec.threshold)
    }

    @Test
    fun aBeepInTheFirstMomentsDoesNotRaiseTheThreshold() {
        val rec = PromptRecorder(timeoutS = 30)
        repeat(3) { rec.processFrame(frame(1500)) }
        repeat(FLOOR_FRAMES - 3) { rec.processFrame(frame(0)) }
        assertEquals("the cue is before the floor window", MIN_THRESHOLD, rec.threshold)
        assertFalse(rec.speechStarted)
    }

    @Test
    fun aNoisyRoomDoesNotCountItsOwnNoiseAsSpeech() {
        val rec = PromptRecorder(timeoutS = 30)
        rec.lead(1000)
        assertNull(rec.feed(20, 1000))
        assertFalse("the room's hum is not speech", rec.speechStarted)
    }

    @Test
    fun theUserSpeakingAtOnceKeepsTheFirstWord() {
        val rec = PromptRecorder(timeoutS = 60)
        rec.lead(0)
        val speechFrames = 19
        assertNull(rec.feed(speechFrames, 3000))
        val end = rec.untilSilenceEnds()
        assertEquals(EndReason.SILENCE, end.reason)
        val loud = pcmOf(end.wav).count { it == 3000.toShort() }
        assertEquals("every speech frame from the first word on is kept", speechFrames * CAPTURE_SAMPLES, loud)
    }

    @Test
    fun aClickDoesNotStartSpeech() {
        val rec = PromptRecorder(timeoutS = 60)
        rec.lead(0)
        assertNull(rec.feed(1, 3000))
        assertNull(rec.feed(30, 0))
        assertFalse(rec.speechStarted)
    }

    @Test
    fun aBlipThenSilenceThenSpeechStillWaitsAndCapturesTheSpeech() {
        val rec = PromptRecorder(timeoutS = 60)
        val blipAtMs = 1_200L
        repeat((4_000 / FRAME_MS).toInt()) { i ->
            val level: Short = if (i * FRAME_MS == blipAtMs) 3000 else 0
            assertNull("waiting at frame $i", rec.processFrame(frame(level)))
        }
        assertFalse("the blip is not speech", rec.speechStarted)
        assertNull(rec.feed(25, 3000))
        assertTrue(rec.speechStarted)
        val end = rec.untilSilenceEnds()
        assertEquals(EndReason.SILENCE, end.reason)
        assertTrue(pcmOf(end.wav).any { it == 3000.toShort() })
    }

    @Test
    fun aShortVoicedRunBelowTheMinimumGoesBackToWaiting() {
        val rec = PromptRecorder(timeoutS = 60)
        rec.lead(0)
        assertNull(rec.feed(3, 3000))
        assertNull("silence after the blip ends it, back to waiting", rec.feed(40, 0))
        assertFalse(rec.speechStarted)
        assertNull(rec.feed(25, 3000))
        assertTrue(rec.speechStarted)
        val end = rec.feed(40, 0)
        assertEquals(EndReason.SILENCE, end!!.reason)
        assertTrue(end.wav.size > 44)
    }

    @Test
    fun noEndComesBeforeSpeechAndNoSpeechEndsQuietlyAtTheTimeout() {
        val rec = PromptRecorder(timeoutS = 60)
        val framesBeforeTimeout = (NO_SPEECH_TIMEOUT_MS / FRAME_MS).toInt() - 1
        repeat(framesBeforeTimeout) { assertNull("quiet before the timeout", rec.processFrame(frame(0))) }
        val end = rec.processFrame(frame(0))
        assertEquals(EndReason.NO_SPEECH, end!!.reason)
        assertEquals(0, end.wav.size)
    }

    @Test
    fun silenceEndsThePromptOnlyAfterSpeechAndAfterTheEndSilence() {
        val rec = PromptRecorder(timeoutS = 60)
        rec.lead(0)
        assertNull(rec.feed(20, 3000))
        var end: PromptResult? = null
        var silentFrames = 0
        while (end == null) {
            end = rec.processFrame(frame(0))
            silentFrames++
            assertTrue("the prompt must end", silentFrames < 200)
        }
        assertEquals(EndReason.SILENCE, end.reason)
        val silenceMs = silentFrames * FRAME_MS
        assertTrue("ended after about $silenceMs ms of silence", silenceMs in SILENCE_END_MS..(SILENCE_END_MS + 2 * FRAME_MS))
    }

    @Test
    fun aOneWordStopOfAboutThreeTenthsOfASecondIsKept() {
        val rec = PromptRecorder(timeoutS = 60)
        rec.lead(0)
        assertNull(rec.feed(4, 3000))
        val end = rec.feed(30, 0)
        assertEquals(EndReason.SILENCE, end!!.reason)
        assertTrue(pcmOf(end.wav).any { it == 3000.toShort() })
    }

    @Test
    fun aPromptWithTooLittleSpeechIsCancelledNotSent() {
        val rec = PromptRecorder(timeoutS = 60)
        rec.lead(0)
        assertNull(rec.feed(3, 3000))
        val end = rec.feed(200, 0)
        assertEquals(EndReason.NO_SPEECH, end!!.reason)
        assertEquals(0, end.wav.size)
    }

    @Test
    fun aUserTapWithSpeechKeepsTheWav() {
        val rec = PromptRecorder(timeoutS = 60)
        rec.lead(0)
        assertNull(rec.feed(15, 3000))
        val end = rec.finish(EndReason.USER_DONE)
        assertEquals(EndReason.USER_DONE, end.reason)
        assertEquals("RIFF", String(end.wav, 0, 4))
    }

    @Test
    fun cancelledPromptIsAlwaysCancelledEvenWhenShort() {
        val rec = PromptRecorder(timeoutS = 60)
        rec.processFrame(frame(0))
        val end = rec.finish(EndReason.USER_CANCEL)
        assertEquals(EndReason.USER_CANCEL, end.reason)
    }

    @Test
    fun theMeterReportsPeakAndRmsAndResets() {
        val rec = PromptRecorder(timeoutS = 60)
        rec.processFrame(frame(400))
        rec.processFrame(frame(-800))
        val first = rec.takeMeter()
        assertEquals(800, first.peak)
        assertEquals(632, first.rms)
        assertEquals(Meter(0, 0), rec.takeMeter())
    }
}
