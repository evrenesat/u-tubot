package dev.utubot.phone.voice

import dev.utubot.phone.net.Spoken
import dev.utubot.phone.audio.SAMPLE_RATE
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

private const val FRAME_MS = TEST_FRAME_SAMPLES * 1000L / SAMPLE_RATE

/** Frames of a constant level: the fake clock of these tests is the sample count, so no wall time is involved. */
private fun frames(ms: Long, level: Short): List<ShortArray> {
    val n = (ms / FRAME_MS).toInt()
    return List(n) { ShortArray(TEST_FRAME_SAMPLES) { level } }
}

private const val PRE_TRIGGER_MS = 3_000L
private fun dataBytes(wav: ByteArray) = wav.size - 44

/** Explicit capture: no noise floor and no voice gate while recording, a wake-started capture keeps its pre-roll. */
@OptIn(ExperimentalCoroutinesApi::class)
class ExplicitCaptureTest {
    @Test
    fun speechAfterARoomToneLeadInIsKept() {
        val rec = PromptRecorder(capS = 60)
        repeat(1_000 / FRAME_MS.toInt()) { rec.processFrame(REC_QUIET) }
        repeat(20) { rec.processFrame(REC_LOUD) }
        val result = rec.finish(EndReason.USER_DONE)
        assertTrue("the speech after a second of room tone is counted as voice", result.voicedMs >= 600)
    }

    @Test
    fun aQuietStartDoesNotSetAFloorThatHidesTheSpeechAfterIt() {
        val rec = PromptRecorder(capS = 60)
        repeat(60) { rec.processFrame(REC_LOUD) }
        repeat(20) { rec.processFrame(REC_QUIET) }
        val result = rec.finish(EndReason.USER_DONE)
        assertEquals("a loud start is voice, the silence after it is not", 60 * FRAME_MS, result.voicedMs)
    }

    @Test
    fun twelveSecondsOfSilenceDoesNotEndAnExplicitCapture() {
        val rec = PromptRecorder(capS = 60)
        for (frame in frames(12_000, 0)) assertNull(rec.processFrame(frame))
        val result = rec.finish(EndReason.USER_DONE)
        assertEquals(EndReason.USER_DONE, result.reason)
        assertTrue(result.durationMs >= 11_900)
    }

    @Test
    fun aSecondTapSendsEverythingRecorded() = runTest {
        val api = FakeApi()
        val transcripts = mutableListOf<Spoken>()
        val loop = VoiceLoop(this, api, null, FakeSpeaker(), FakeCue(), { 60 }, null, { transcripts += it }, { error(it) })
        loop.tap()
        frames(12_000, 0).forEach { loop.onFrame(it) }
        frames(2_000, 3000).forEach { loop.onFrame(it) }
        loop.tap()
        advanceUntilIdle()
        assertEquals(1, api.speechCalls)
        val frames = (12_000 / FRAME_MS + 2_000 / FRAME_MS).toInt()
        assertEquals("every frame of the recording is sent, silence included", frames * TEST_FRAME_SAMPLES * 2, dataBytes(api.lastWav))
        assertEquals(listOf(Spoken("what is this")), transcripts)
    }

    @Test
    fun aWakeStartedCaptureKeepsThePreRollMinusThePhraseTail() = runTest {
        val wake = FakeWake()
        val api = FakeApi()
        val transcripts = mutableListOf<Spoken>()
        val loop = VoiceLoop(this, api, wake, FakeSpeaker(), FakeCue(), { 60 }, "en", { transcripts += it }, { error(it) })
        loop.start()
        frames(4_000, 0).forEach { loop.onFrame(it) }
        wake.fire = true
        loop.onFrame(ShortArray(TEST_FRAME_SAMPLES) { 9 })
        assertEquals(VoiceState.Recording, loop.state.value.state)
        frames(2_000, 3000).forEach { loop.onFrame(it) }
        loop.tap()
        advanceUntilIdle()
        val expectedMs = (PRE_TRIGGER_MS - WAKE_PHRASE_TRIM_MS) + FRAME_MS + 2_000
        val sentMs = dataBytes(api.lastWav) / 2 * 1000 / 16_000
        assertTrue("the pre-roll (3 s minus the phrase tail) plus the speech after it, got $sentMs ms", kotlin.math.abs(sentMs - expectedMs) <= 2 * FRAME_MS)
        loop.stop()
    }

    @Test
    fun aTapStartedCaptureStartsAtTheTapWithNoPreRoll() = runTest {
        val api = FakeApi()
        val loop = VoiceLoop(this, api, FakeWake(), FakeSpeaker(), FakeCue(), { 60 }, null, {}, { error(it) })
        loop.start()
        frames(3_000, 0).forEach { loop.onFrame(it) }
        loop.tap()
        frames(1_000, 0).forEach { loop.onFrame(it) }
        frames(1_000, 3000).forEach { loop.onFrame(it) }
        loop.tap()
        advanceUntilIdle()
        val sentMs = dataBytes(api.lastWav) / 2 * 1000 / 16_000
        assertTrue("only what came after the tap is sent, got $sentMs ms", sentMs in 1_900..2_100)
        loop.stop()
    }

    @Test
    fun thePreTriggerBufferHoldsThreeSecondsAndDropsThePhraseTail() {
        val buffer = PreTriggerBuffer()
        repeat(4 * 16_000 / TEST_FRAME_SAMPLES) { buffer.push(ShortArray(TEST_FRAME_SAMPLES) { 1 }) }
        assertEquals(3 * 16_000, buffer.snapshot().size)
        assertEquals((3 * 16_000) - WAKE_PHRASE_TRIM_MS.toInt() * 16, buffer.snapshot(dropTailMs = WAKE_PHRASE_TRIM_MS).size)
    }
}
