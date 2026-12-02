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
    var speechText = "what is this"
    override suspend fun screen(waitMs: Int?, have: Int?) = ScreenView()
    override suspend fun frame(): ByteArray? = null
    override suspend fun ask(question: String): AskCreated = error("the loop no longer asks natively")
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
    fun wakeWordRunsTheLoopAndHandsTheTranscriptToThePage() = runTest {
        val api = FakeApi()
        val speaker = FakeSpeaker()
        val cue = FakeCue()
        val wake = FakeWake()
        val transcripts = mutableListOf<String>()
        val loop = VoiceLoop(this, api, wake, speaker, cue, { 15 }, "en", { transcripts += it }, { error("unexpected $it") })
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
            listOf(VoiceState.Idle, VoiceState.Listening, VoiceState.Recording, VoiceState.Transcribing, VoiceState.Listening),
            seen,
        )
        assertEquals(listOf("what is this"), transcripts)
        assertTrue("the page speaks, not the loop", speaker.spoken.isEmpty())
        assertEquals(1, cue.heard)
        assertEquals(1, cue.finished)
        assertEquals("RIFF", String(api.lastWav, 0, 4))
        assertTrue(api.lastWav.size > 44)
    }

    @Test
    fun tapWorksWithoutWakeWordAndSecondTapEndsTheRecording() = runTest {
        val api = FakeApi()
        val speaker = FakeSpeaker()
        val transcripts = mutableListOf<String>()
        val loop = VoiceLoop(this, api, null, speaker, FakeCue(), { 15 }, null, { transcripts += it }, { error(it) })
        loop.tap()
        assertEquals(VoiceState.Recording, loop.state.value.state)
        repeat(5) { loop.onFrame(LOUD) }
        loop.tap()
        advanceUntilIdle()
        assertEquals("no wake word: back to idle, not listening", VoiceState.Idle, loop.state.value.state)
        assertEquals(1, transcripts.size)
    }

    @Test
    fun newPromptStopsSpeaking() = runTest {
        val speaker = FakeSpeaker()
        val loop = VoiceLoop(this, FakeApi(), null, speaker, FakeCue(), { 15 }, null, {}, { error(it) })
        loop.start()
        val stopsBefore = speaker.stops
        loop.tap()
        assertEquals(VoiceState.Recording, loop.state.value.state)
        assertTrue(speaker.stops > stopsBefore)
    }

    @Test
    fun transcriptionErrorIsReportedAndTheLoopRests() = runTest {
        val errors = mutableListOf<String>()
        val api = object : PhoneApi by FakeApi() {
            override suspend fun speech(wav: ByteArray, language: String?): String = throw java.io.IOException("Busy, try again")
        }
        val loop = VoiceLoop(this, api, null, FakeSpeaker(), FakeCue(), { 15 }, null, {}, { errors += it })
        loop.start()
        loop.tap()
        loop.tap()
        advanceUntilIdle()
        assertEquals(listOf("Busy, try again"), errors)
        assertEquals(VoiceState.Idle, loop.state.value.state)
    }

    @Test
    fun stopReturnsToIdle() = runTest {
        val speaker = FakeSpeaker()
        val loop = VoiceLoop(this, FakeApi(), null, speaker, FakeCue(), { 15 }, null, {}, { error(it) })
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

    @Test
    fun withoutAWakeWordNothingIsEverListeningBetweenTurns() = runTest {
        val loop = VoiceLoop(this, FakeApi(), null, FakeSpeaker(), FakeCue(), { 15 }, null, {}, { error(it) })
        val seen = mutableListOf<VoiceState>()
        backgroundScope.launch(UnconfinedTestDispatcher(testScheduler)) { loop.state.collect { if (seen.lastOrNull() != it.state) seen += it.state } }
        loop.start()
        loop.tap()
        speakAndFall(loop)
        advanceUntilIdle()
        assertEquals(listOf(VoiceState.Idle, VoiceState.Recording, VoiceState.Transcribing, VoiceState.Idle), seen)
    }

    @Test
    fun cancelReturnsToRestWithoutTranscribing() = runTest {
        val api = FakeApi()
        val loop = VoiceLoop(this, api, null, FakeSpeaker(), FakeCue(), { 15 }, null, {}, { error(it) })
        loop.tap()
        repeat(3) { loop.onFrame(LOUD) }
        loop.cancelPrompt()
        advanceUntilIdle()
        assertEquals(VoiceState.Idle, loop.state.value.state)
        assertEquals(0, api.speechCalls)
    }

    @Test
    fun playbackIsSpeakingAndFramesAreNeverRecordedOrDetectedOverIt() = runTest {
        val api = FakeApi()
        val wake = FakeWake()
        val loop = VoiceLoop(this, api, wake, FakeSpeaker(), FakeCue(), { 15 }, "en", {}, { error(it) })
        loop.start()
        loop.playbackStarted()
        assertEquals(VoiceState.Speaking, loop.state.value.state)
        wake.fire = true
        repeat(100) { loop.onFrame(LOUD) }
        assertEquals("the phone's own voice is not a wake word and not a prompt", VoiceState.Speaking, loop.state.value.state)
        assertTrue(wake.fire)
        testScheduler.runCurrent()
        assertEquals(0, api.speechCalls)
        loop.playbackEnded()
        assertEquals(VoiceState.Listening, loop.state.value.state)
    }

    @Test
    fun playbackEndReturnsToIdleWithoutWakeWord() = runTest {
        val loop = VoiceLoop(this, FakeApi(), null, FakeSpeaker(), FakeCue(), { 15 }, null, {}, { error(it) })
        loop.start()
        loop.playbackStarted()
        loop.playbackEnded()
        assertEquals(VoiceState.Idle, loop.state.value.state)
    }

    @Test
    fun tapWhileSpeakingAsksThePageToStopAndRecordsOnlyAfterPlaybackEnded() = runTest {
        val speaker = FakeSpeaker()
        var stopAsked = 0
        val loop = VoiceLoop(this, FakeApi(), null, speaker, FakeCue(), { 15 }, null, {}, { error(it) }, { stopAsked++ })
        loop.start()
        loop.playbackStarted()
        val stops = speaker.stops
        loop.tap()
        assertTrue(speaker.stops > stops)
        assertEquals(1, stopAsked)
        assertEquals("still playing until the page says it stopped", VoiceState.Speaking, loop.state.value.state)
        loop.onFrame(LOUD)
        loop.playbackEnded()
        assertEquals(VoiceState.Recording, loop.state.value.state)
        testScheduler.runCurrent()
    }

    @Test
    fun tapWhileSpeakingRecordsAtOnceWhenThePageStopsInline() = runTest {
        lateinit var loop: VoiceLoop
        loop = VoiceLoop(this, FakeApi(), null, FakeSpeaker(), FakeCue(), { 15 }, null, {}, { error(it) }, { loop.playbackEnded() })
        loop.start()
        loop.playbackStarted()
        loop.tap()
        assertEquals(VoiceState.Recording, loop.state.value.state)
        loop.stop()
    }

    @Test
    fun tapWhileSpeakingRecordsAnywayWhenThePageNeverAnswers() = runTest {
        var stuck = 0
        val loop = VoiceLoop(this, FakeApi(), null, FakeSpeaker(), FakeCue(), { 15 }, null, {}, { error(it) }, {}, { stuck++ })
        loop.start()
        loop.playbackStarted()
        loop.tap()
        testScheduler.advanceTimeBy(STOP_WAIT_MS + 1)
        testScheduler.runCurrent()
        assertEquals(VoiceState.Recording, loop.state.value.state)
        assertEquals(1, stuck)
        loop.stop()
    }

    @Test
    fun playbackDuringATurnMakesTheTurnRestInSpeaking() = runTest {
        val loop = VoiceLoop(this, FakeApi(), null, FakeSpeaker(), FakeCue(), { 15 }, null, {}, { error(it) })
        loop.tap()
        loop.playbackStarted()
        assertEquals(VoiceState.Recording, loop.state.value.state)
        loop.tap()
        testScheduler.runCurrent()
        assertEquals("audio still plays: never rest in Idle or Listening over it", VoiceState.Speaking, loop.state.value.state)
        loop.playbackEnded()
        assertEquals(VoiceState.Idle, loop.state.value.state)
        loop.stop()
    }

    @Test
    fun cancelWhileAudioPlaysRestsInSpeaking() = runTest {
        val loop = VoiceLoop(this, FakeApi(), null, FakeSpeaker(), FakeCue(), { 15 }, null, {}, { error(it) })
        loop.tap()
        loop.playbackStarted()
        loop.cancelPrompt()
        assertEquals(VoiceState.Speaking, loop.state.value.state)
        loop.stop()
    }

    @Test
    fun aPageThatNeverEndsItsAudioCannotKeepTheLoopSpeakingForever() = runTest {
        var stuck = 0
        val loop = VoiceLoop(this, FakeApi(), null, FakeSpeaker(), FakeCue(), { 15 }, null, {}, { error(it) }, {}, { stuck++ })
        loop.start()
        loop.playbackStarted()
        testScheduler.advanceTimeBy(MAX_SPEAKING_MS + 1)
        testScheduler.runCurrent()
        assertEquals(VoiceState.Idle, loop.state.value.state)
        assertEquals(1, stuck)
    }

    @Test
    fun recordingReportsAnInputLevelAtMostTenTimesASecond() = runTest {
        val loop = VoiceLoop(this, FakeApi(), null, FakeSpeaker(), FakeCue(), { 15 }, null, {}, { error(it) })
        val levels = mutableListOf<Int>()
        backgroundScope.launch(UnconfinedTestDispatcher(testScheduler)) { loop.level.collect { levels += it } }
        loop.tap()
        repeat(62) { loop.onFrame(if (it % 2 == 0) LOUD else QUIET) }
        assertTrue(levels.any { it in 1..LEVEL_STEPS })
        assertTrue("about two seconds of frames gave ${levels.size} updates", levels.size <= 22)
        loop.stop()
    }
}
