package dev.utubot.phone.voice

import dev.utubot.phone.audio.SAMPLE_RATE
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

private const val CAPTURE_FRAME_MS = TEST_FRAME_SAMPLES * 1000L / SAMPLE_RATE

private fun wakeFrames(ms: Long, level: Short): List<ShortArray> =
    List((ms / CAPTURE_FRAME_MS).toInt()) { ShortArray(TEST_FRAME_SAMPLES) { level } }

private fun frames(ms: Long, level: Short): List<ShortArray> = wakeFrames(ms, level)

/** An untapped capture: 2.5 s of silence after speech ends it, and the wake cap is 30 s, not the tap cap. */
@OptIn(ExperimentalCoroutinesApi::class)
class WakeCaptureTest {
    @Test
    fun aWakeCaptureEndsOnSilenceAfterItsSpeech() {
        val rec = PromptRecorder(capS = 240, timeoutS = 0, silenceEndMs = WAKE_SILENCE_END_MS)
        repeat(20) { assertNull(rec.processFrame(ROOM)) }
        repeat(20) { assertNull(rec.processFrame(REC_LOUD)) }
        var end: PromptResult? = null
        var silentFrames = 0
        for (frame in wakeFrames(4_000, 0)) {
            if (end == null) end = rec.processFrame(frame)
            if (end == null) silentFrames++
        }
        assertTrue("the recording ended on silence after speech, not at the cap", end != null)
        assertEquals(EndReason.SILENCE, end!!.reason)
        val silentMs = silentFrames * CAPTURE_FRAME_MS
        assertTrue("it ends after 2.5 s of silence, got $silentMs ms", silentMs in 2_400..2_600)
    }

    @Test
    fun aWakeCaptureWithNoSpeechYetIsNotEndedBySilence() {
        val rec = PromptRecorder(capS = 240, timeoutS = 0, silenceEndMs = WAKE_SILENCE_END_MS)
        for (frame in wakeFrames(6_000, 0)) assertNull("silence before any speech does not end it", rec.processFrame(frame))
    }

    @Test
    fun aWakeCaptureHitsTheThirtySecondCapWithSpeech() {
        val rec = PromptRecorder(capS = DEFAULT_WAKE_MAX_RECORD_S, timeoutS = 0, silenceEndMs = WAKE_SILENCE_END_MS)
        assertEquals(30, DEFAULT_WAKE_MAX_RECORD_S)
        var end: PromptResult? = null
        for (frame in wakeFrames(40_000, 3000)) if (end == null) end = rec.processFrame(frame)
        assertEquals(EndReason.CAP, end!!.reason)
        assertTrue("the cap ends it at or just past 30 s, got ${end!!.durationMs}", end!!.durationMs in 30_000..(30_000 + CAPTURE_FRAME_MS))
    }

    @Test
    fun aTapCaptureIsNotEndedBySilence() {
        val rec = PromptRecorder(capS = 240)
        repeat(20) { assertNull(rec.processFrame(REC_LOUD)) }
        for (frame in wakeFrames(10_000, 0)) assertNull("a tap capture never ends on silence", rec.processFrame(frame))
        assertEquals(EndReason.USER_DONE, rec.finish(EndReason.USER_DONE).reason)
    }

    @Test
    fun aTapStartedCaptureUsesTheTapCapNotTheWakeCap() = runTest {
        val api = FakeApi()
        val loop = VoiceLoop(this, api, null, FakeSpeaker(), FakeCue(), { 240 }, null, {}, {}, wakeMaxRecordS = { 30 })
        loop.tap()
        frames(1_000, 9).forEach { loop.onFrame(it) }
        frames(40_000, 3000).forEach { loop.onFrame(it) }
        assertEquals("a tap recording runs past 30 s", VoiceState.Recording, loop.state.value.state)
        loop.tap()
        advanceUntilIdle()
        loop.stop()
    }

    @Test
    fun aWakeStartedCaptureEndsOnSilenceInTheLoop() = runTest {
        val wake = FakeWake()
        val api = FakeApi()
        val lines = mutableListOf<String>()
        val loop = VoiceLoop(this, api, wake, FakeSpeaker(), FakeCue(), { 240 }, null, {}, { error(it) }, log = { lines += it }, wakeMaxRecordS = { 30 })
        loop.start()
        wake.fire = true
        loop.onFrame(ShortArray(TEST_FRAME_SAMPLES) { 9 })
        assertEquals(VoiceState.Recording, loop.state.value.state)
        frames(1_000, 9).forEach { loop.onFrame(it) }
        frames(4_000, 3000).forEach { loop.onFrame(it) }
        frames(3_000, 0).forEach { loop.onFrame(it) }
        advanceUntilIdle()
        assertEquals(1, api.speechCalls)
        assertTrue(lines.single { it.startsWith("capture end") }.startsWith("capture end reason=silence "))
        assertTrue(lines.single { it.startsWith("capture end") }.contains(" voicedMs="))
        loop.stop()
    }

    @Test
    fun theWakeLimitIsItsOwnSettingAndTheTapCapStays() {
        val defaults = VoiceSettings()
        assertEquals(30, defaults.wakeMaxRecordS)
        assertEquals(240, defaults.maxRecordS)
        assertEquals(5, clampWakeMaxRecord(1))
        assertEquals(240, clampWakeMaxRecord(9_999))
    }
}
