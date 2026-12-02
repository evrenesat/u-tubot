package dev.utubot.phone.voice

import dev.utubot.phone.audio.SAMPLE_RATE
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

private fun frame(level: Short) = ShortArray(TEST_FRAME_SAMPLES) { level }

private const val FRAME_MS = TEST_FRAME_SAMPLES * 1000L / SAMPLE_RATE

class PromptRecorderTest {
    @Test
    fun theThresholdFollowsTheRoomsNoiseFloor() {
        val quiet = PromptRecorder(timeoutS = 30)
        repeat(LEAD_FRAMES) { quiet.processFrame(frame(0)) }
        assertEquals(MIN_THRESHOLD, quiet.threshold)

        val noisy = PromptRecorder(timeoutS = 30)
        repeat(LEAD_FRAMES) { noisy.processFrame(frame(1000)) }
        assertEquals(1000 * THRESHOLD_FACTOR, noisy.threshold)
    }

    @Test
    fun aNoisyRoomDoesNotCountItsOwnNoiseAsSpeech() {
        val rec = PromptRecorder(timeoutS = 30)
        repeat(LEAD_FRAMES) { rec.processFrame(frame(1000)) }
        repeat(200) { rec.processFrame(frame(1000)) }
        assertTrue("the room's hum is not speech", !rec.speechStarted)
    }

    @Test
    fun noEndComesBeforeSpeechAndNoSpeechEndsQuietlyAtTheTimeout() {
        val rec = PromptRecorder(timeoutS = 60)
        val framesBeforeTimeout = (NO_SPEECH_TIMEOUT_MS / FRAME_MS).toInt() - 2
        repeat(framesBeforeTimeout) { assertNull("quiet before the timeout", rec.processFrame(frame(0))) }
        var end: PromptResult? = null
        repeat(5) { if (end == null) end = rec.processFrame(frame(0)) }
        assertEquals(EndReason.NO_SPEECH, end!!.reason)
        assertEquals(0, end!!.wav.size)
    }

    @Test
    fun silenceEndsThePromptOnlyAfterSpeechAndAfterTheEndSilence() {
        val rec = PromptRecorder(timeoutS = 60)
        repeat(LEAD_FRAMES) { assertNull(rec.processFrame(frame(0))) }
        repeat(20) { assertNull(rec.processFrame(frame(3000))) }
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
    fun preRollKeepsAboutThreeHundredMillisecondsBeforeTheSpeech() {
        val rec = PromptRecorder(timeoutS = 60)
        repeat(LEAD_FRAMES) { rec.processFrame(frame(0)) }
        val speechFrames = 20
        repeat(speechFrames) { rec.processFrame(frame(3000)) }
        val end = rec.finish(EndReason.USER_DONE)
        val pcmSamples = (end.wav.size - 44) / 2
        val preRollSamples = pcmSamples - speechFrames * TEST_FRAME_SAMPLES
        val lower = (PRE_ROLL_MS * SAMPLE_RATE / 1000).toInt()
        assertTrue("pre-roll $preRollSamples samples", preRollSamples in lower until lower + TEST_FRAME_SAMPLES * 2)
    }

    @Test
    fun aPromptWithTooLittleSpeechIsCancelledNotSent() {
        val rec = PromptRecorder(timeoutS = 60)
        repeat(LEAD_FRAMES) { rec.processFrame(frame(0)) }
        repeat(5) { rec.processFrame(frame(3000)) }
        var end: PromptResult? = null
        repeat(200) { if (end == null) end = rec.processFrame(frame(0)) }
        assertEquals(EndReason.NO_SPEECH, end!!.reason)
        assertEquals(0, end!!.wav.size)
    }

    @Test
    fun aUserTapWithSpeechKeepsTheWav() {
        val rec = PromptRecorder(timeoutS = 60)
        repeat(LEAD_FRAMES) { rec.processFrame(frame(0)) }
        repeat(LOUD_FRAMES) { rec.processFrame(frame(3000)) }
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
