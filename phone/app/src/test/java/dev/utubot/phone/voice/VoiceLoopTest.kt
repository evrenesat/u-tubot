package dev.utubot.phone.voice

import dev.utubot.phone.model.Ask
import dev.utubot.phone.model.AskCreated
import dev.utubot.phone.model.ScreenView
import dev.utubot.phone.net.PhoneApi
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.toList
import kotlinx.coroutines.launch
import kotlinx.coroutines.test.UnconfinedTestDispatcher
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

private val LOUD = ShortArray(FRAME_SAMPLES) { 3000 }
private val QUIET = ShortArray(FRAME_SAMPLES)
private const val SILENCE_FRAMES = 60

private class FakeApi(private val answers: MutableList<String> = mutableListOf("working", "done")) : PhoneApi {
    var speechCalls = 0
    var lastWav = ByteArray(0)
    val questions = mutableListOf<String>()
    var speechText = "what is this"
    override suspend fun screen(waitMs: Int?, have: Int?) = ScreenView()
    override suspend fun frame(): ByteArray? = null
    override suspend fun ask(question: String): AskCreated {
        questions += question
        return AskCreated("a1", "queued")
    }
    override suspend fun asks(): List<Ask> {
        val status = if (answers.size > 1) answers.removeAt(0) else answers[0]
        return listOf(Ask("a1", "q", status, if (status == "done") "It is a **film**." else null))
    }
    override suspend fun frameUrl(path: String): ByteArray? = null
    override suspend fun speech(wav: ByteArray, language: String?): String {
        speechCalls++
        lastWav = wav
        return speechText
    }
}

private class FakeSpeaker(private val hold: Boolean = false) : Speaker {
    val spoken = mutableListOf<String>()
    var stops = 0
    private var gate = CompletableDeferred<Unit>()
    override suspend fun speak(text: String) {
        spoken += text
        if (hold) gate.await()
    }
    override fun stop() {
        stops++
        gate.complete(Unit)
        gate = CompletableDeferred()
    }
}

private class FakeCue : Cue {
    var heard = 0
    var finished = 0
    override fun heard() { heard++ }
    override fun finished() { finished++ }
}

private class FakeWake : WakeDetector {
    var fire = false
    override fun detect(frame: ShortArray): Boolean = fire.also { fire = false }
}

@OptIn(ExperimentalCoroutinesApi::class)
class VoiceLoopTest {
    private fun speakAndFall(loop: VoiceLoop) {
        repeat(10) { loop.onFrame(LOUD) }
        repeat(SILENCE_FRAMES) { loop.onFrame(QUIET) }
    }

    @Test
    fun wakeWordRunsTheWholeLoopAndReadsTheAnswer() = runTest {
        val api = FakeApi()
        val speaker = FakeSpeaker()
        val cue = FakeCue()
        val wake = FakeWake()
        val asked = mutableListOf<Ask>()
        val loop = VoiceLoop(this, api, wake, speaker, cue, { 15 }, { true }, "en", { asked += it }, { error("unexpected $it") }, pollMs = 10)
        val seen = mutableListOf<VoiceState>()
        backgroundScope.launch(UnconfinedTestDispatcher(testScheduler)) { loop.state.collect { if (seen.lastOrNull() != it.state) seen += it.state } }

        loop.start()
        loop.onFrame(QUIET)
        assertEquals(VoiceState.Listening, loop.state.value.state)
        wake.fire = true
        loop.onFrame(QUIET)
        assertEquals(VoiceState.Recording, loop.state.value.state)
        speakAndFall(loop)
        advanceUntilIdle()

        assertEquals(
            listOf(VoiceState.Idle, VoiceState.Listening, VoiceState.Recording, VoiceState.Transcribing, VoiceState.Asking, VoiceState.Speaking, VoiceState.Listening),
            seen,
        )
        assertEquals(listOf("what is this"), api.questions)
        assertEquals("a1", asked.single().id)
        assertEquals(listOf("It is a **film**."), speaker.spoken)
        assertEquals(1, cue.heard)
        assertEquals(1, cue.finished)
        assertEquals("RIFF", String(api.lastWav, 0, 4))
        assertTrue(api.lastWav.size > 44)
    }

    @Test
    fun tapWorksWithoutWakeWordAndSecondTapEndsTheRecording() = runTest {
        val api = FakeApi()
        val speaker = FakeSpeaker()
        val loop = VoiceLoop(this, api, null, speaker, FakeCue(), { 15 }, { false }, null, {}, { error(it) }, pollMs = 10)
        loop.tap()
        assertEquals(VoiceState.Recording, loop.state.value.state)
        repeat(5) { loop.onFrame(LOUD) }
        loop.tap()
        advanceUntilIdle()
        assertEquals(VoiceState.Listening, loop.state.value.state)
        assertEquals(1, api.questions.size)
        assertTrue("read aloud off", speaker.spoken.isEmpty())
    }

    @Test
    fun newPromptStopsSpeaking() = runTest {
        val speaker = FakeSpeaker(hold = true)
        val loop = VoiceLoop(this, FakeApi(), null, speaker, FakeCue(), { 15 }, { true }, null, {}, { error(it) }, pollMs = 10)
        loop.start()
        loop.tap()
        repeat(5) { loop.onFrame(LOUD) }
        loop.tap()
        advanceUntilIdle()
        assertEquals(VoiceState.Speaking, loop.state.value.state)
        val stopsBefore = speaker.stops
        loop.tap()
        assertEquals(VoiceState.Recording, loop.state.value.state)
        assertTrue(speaker.stops > stopsBefore)
    }

    @Test
    fun transcriptionErrorIsReportedAndLoopKeepsListening() = runTest {
        val errors = mutableListOf<String>()
        val api = object : PhoneApi by FakeApi() {
            override suspend fun speech(wav: ByteArray, language: String?): String = throw java.io.IOException("Busy, try again")
        }
        val loop = VoiceLoop(this, api, null, FakeSpeaker(), FakeCue(), { 15 }, { true }, null, {}, { errors += it }, pollMs = 10)
        loop.start()
        loop.tap()
        loop.tap()
        advanceUntilIdle()
        assertEquals(listOf("Busy, try again"), errors)
        assertEquals(VoiceState.Listening, loop.state.value.state)
    }

    @Test
    fun stopReturnsToIdle() = runTest {
        val speaker = FakeSpeaker()
        val loop = VoiceLoop(this, FakeApi(), null, speaker, FakeCue(), { 15 }, { true }, null, {}, { error(it) }, pollMs = 10)
        loop.start()
        loop.tap()
        loop.stop()
        advanceUntilIdle()
        assertEquals(VoiceState.Idle, loop.state.value.state)
    }

    @Test
    fun recorderStopsOnSilenceAfterSpeechAndOnTimeout() {
        val rec = PromptRecorder(timeoutS = 2)
        var result: PromptResult? = null
        repeat(10) { assertEquals(null, rec.processFrame(LOUD)) }
        repeat(SILENCE_FRAMES) { if (result == null) result = rec.processFrame(QUIET) }
        assertEquals(EndReason.SILENCE, result!!.reason)

        val never = PromptRecorder(timeoutS = 2)
        var end: PromptResult? = null
        repeat(100) { if (end == null) end = never.processFrame(QUIET) }
        assertEquals(EndReason.TIMEOUT, end!!.reason)
    }
}
