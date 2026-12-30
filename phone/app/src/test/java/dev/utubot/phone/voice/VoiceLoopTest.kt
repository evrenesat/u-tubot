package dev.utubot.phone.voice

import dev.utubot.phone.net.PhoneApi
import dev.utubot.phone.net.Spoken
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.toList
import kotlinx.coroutines.launch
import kotlinx.coroutines.test.UnconfinedTestDispatcher
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

internal val LOUD = ShortArray(TEST_FRAME_SAMPLES) { 3000 }
internal val QUIET = ShortArray(TEST_FRAME_SAMPLES)

/** Room tone of a real phone (rms about 9): the noise floor a recording is measured against. */
internal val ROOM = ShortArray(TEST_FRAME_SAMPLES) { if (it % 2 == 0) 9 else -9 }

internal class FakeApi : PhoneApi {
    var speechCalls = 0
    var lastWav = ByteArray(0)
    var speechText = "what is this"

    /** The language the recogniser heard, as the server answers it; null when it says none. */
    var speechLanguage: String? = null
    override suspend fun speech(wav: ByteArray, language: String?): Spoken {
        speechCalls++
        lastWav = wav
        return Spoken(speechText, speechLanguage)
    }
}

internal class FakeSpeaker(private val hold: Boolean = false) : Speaker {
    val spoken = mutableListOf<String>()
    var stops = 0
    var lastVolume = 1f
    override fun setVolume(volume: Float) { lastVolume = volume }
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

internal class FakeCue : Cue {
    var heard = 0
    var finished = 0
    override fun heard() { heard++ }
    override fun finished() { finished++ }
}

internal class FakeWake : WakeDetector {
    var fire = false
    var resets = 0
    var detected = 0
    var fed = 0
    var bargeOn = false
    override fun feed(frame: ShortArray) { fed++ }
    override fun setBargeIn(on: Boolean) { bargeOn = on }
    override fun detect(frame: ShortArray): String? = (if (fire) KEYWORD_ASK else null).also { fire = false; detected++ }
    override fun reset() { resets++ }
}

@OptIn(ExperimentalCoroutinesApi::class)
class VoiceLoopTest {
    /** Speaks, then the user ends the recording with a tap: an explicit recording never ends on silence. */
    private fun speakAndFall(loop: VoiceLoop) {
        repeat(20) { loop.onFrame(ROOM) }
        repeat(10) { loop.onFrame(LOUD) }
        loop.tap()
    }

    /** Speech with pauses between the words: quiet frames keep the noise floor low, as a real question does. */
    private fun speechWithPauses(loop: VoiceLoop, seconds: Int) {
        repeat(seconds * 16_000 / TEST_FRAME_SAMPLES) {
            loop.onFrame(LOUD)
            loop.onFrame(ROOM)
        }
    }

    /** Speaks two seconds (a question a wake capture keeps), then the user ends the recording with a tap. */
    private fun speakLongAndFall(loop: VoiceLoop) {
        repeat(20) { loop.onFrame(ROOM) }
        repeat(16_000 * 2 / TEST_FRAME_SAMPLES + 1) { loop.onFrame(LOUD) }
        loop.tap()
    }

    @Test
    fun wakeWordRunsTheLoopAndHandsTheTranscriptToThePage() = runTest {
        val api = FakeApi()
        val speaker = FakeSpeaker()
        val cue = FakeCue()
        val wake = FakeWake()
        val transcripts = mutableListOf<Spoken>()
        val loop = VoiceLoop(this, api, wake, speaker, cue, { 15 }, "en", { transcripts += it }, { error("unexpected $it") })
        val seen = mutableListOf<VoiceState>()
        backgroundScope.launch(UnconfinedTestDispatcher(testScheduler)) { loop.state.collect { if (seen.lastOrNull() != it.state) seen += it.state } }

        loop.start()
        loop.onFrame(QUIET)
        assertEquals(VoiceState.Listening, loop.state.value.state)
        wake.fire = true
        loop.onFrame(QUIET)
        assertEquals(VoiceState.Recording, loop.state.value.state)
        speakLongAndFall(loop)
        advanceUntilIdle()

        assertEquals(
            listOf(VoiceState.Idle, VoiceState.Listening, VoiceState.Recording, VoiceState.Transcribing, VoiceState.Listening),
            seen,
        )
        assertEquals(listOf(Spoken("what is this")), transcripts)
        assertTrue("the page speaks, not the loop", speaker.spoken.isEmpty())
        assertEquals(1, cue.heard)
        assertEquals(1, cue.finished)
        assertEquals("RIFF", String(api.lastWav, 0, 4))
        assertTrue(api.lastWav.size > 44)
    }

    @Test
    fun theLanguageTheRecogniserHeardRidesWithTheQuestionToThePage() = runTest {
        val api = FakeApi().apply { speechLanguage = "tr" }
        val transcripts = mutableListOf<Spoken>()
        val loop = VoiceLoop(this, api, null, FakeSpeaker(), FakeCue(), { 15 }, null, { transcripts += it }, { error(it) })
        loop.tap()
        repeat(20) { loop.onFrame(ROOM) }
        repeat(40) { loop.onFrame(LOUD) }
        loop.tap()
        advanceUntilIdle()
        assertEquals("the page asks in the language the question was spoken in", listOf(Spoken("what is this", "tr")), transcripts)
    }

    @Test
    fun aQuestionWithNoHeardLanguageRidesWithNone() = runTest {
        val transcripts = mutableListOf<Spoken>()
        val loop = VoiceLoop(this, FakeApi(), null, FakeSpeaker(), FakeCue(), { 15 }, null, { transcripts += it }, { error(it) })
        loop.tap()
        repeat(20) { loop.onFrame(ROOM) }
        repeat(40) { loop.onFrame(LOUD) }
        loop.tap()
        advanceUntilIdle()
        assertEquals(listOf(Spoken("what is this")), transcripts)
    }

    @Test
    fun aTapWhilePausedNeverRecordsAndSaysSoForEveryPauseKind() = runTest {
        for (reason in listOf(PAUSE_REASON_SILENT, PAUSE_REASON_COURTESY, PAUSE_REASON_USER, PAUSE_REASON_PAGE, PAUSE_REASON_OTHER_APP)) {
            val errors = mutableListOf<String>()
            val loop = VoiceLoop(
                this, FakeApi(), null, FakeSpeaker(), FakeCue(), { 15 }, null, { error("unexpected $it") }, { errors += it },
                isPaused = { VoiceHub.paused.value }, pausedText = { VoiceHub.pausedText() },
            )
            loop.start()
            VoiceHub.pause(reason)
            loop.pause()
            loop.tap()
            assertEquals("$reason: the loop never records while paused", VoiceState.Idle, loop.state.value.state)
            assertEquals("$reason: the page is told why", 1, errors.size)
            VoiceHub.resume(reason)
            loop.resume()
            loop.tap()
            assertEquals("$reason: a tap records once the microphone is ours", VoiceState.Recording, loop.state.value.state)
            loop.stop()
            advanceUntilIdle()
        }
    }

    @Test
    fun aRefusedTapDuringPlaybackRecoversAfterThePauseEnds() = runTest {
        val wake = FakeWake()
        val errors = mutableListOf<String>()
        val loop = VoiceLoop(
            this, FakeApi(), wake, FakeSpeaker(), FakeCue(), { 15 }, null, { error("unexpected $it") }, { errors += it },
            isPaused = { VoiceHub.paused.value }, pausedText = { VoiceHub.pausedText() },
        )
        loop.start()
        VoiceHub.pause(PAUSE_REASON_PAGE)
        loop.pause()
        loop.playbackStarted()
        loop.playbackEnded()
        loop.tap()
        assertEquals("the refused tap is told why", 1, errors.size)
        assertEquals("a refused tap leaves Idle, not Speaking", VoiceState.Idle, loop.state.value.state)
        VoiceHub.resume(PAUSE_REASON_PAGE)
        loop.resume()
        assertEquals(VoiceState.Listening, loop.state.value.state)
        assertFalse("the barge-in threshold is back to normal", wake.bargeOn)
        loop.onFrame(LOUD)
        assertEquals("the wake word is scored again", 1, wake.detected)
        loop.stop()
        advanceUntilIdle()
    }

    @Test
    fun aRefusedTapWhileTheAppStillPlaysKeepsSpeaking() = runTest {
        val wake = FakeWake()
        val loop = VoiceLoop(
            this, FakeApi(), wake, FakeSpeaker(), FakeCue(), { 15 }, null, { error("unexpected $it") }, { },
            isPaused = { true }, pausedText = { "paused" },
        )
        loop.start()
        loop.playbackStarted()
        loop.pause()
        loop.tap()
        assertEquals(VoiceState.Idle, loop.state.value.state)
        loop.playbackStarted()
        loop.resume()
        assertEquals(VoiceState.Speaking, loop.state.value.state)
        loop.stop()
        advanceUntilIdle()
    }

    @Test
    fun aTapAfterAPauseStopsThePagePlaybackOnceAndSaysSoOnce() = runTest {
        var stopAsked = 0
        val errors = mutableListOf<String>()
        val speaker = FakeSpeaker()
        val loop = VoiceLoop(
            this, FakeApi(), null, speaker, FakeCue(), { 15 }, null, { error("unexpected $it") }, { errors += it },
            onStopPlayback = { stopAsked++ },
            isPaused = { true }, pausedText = { "paused" },
        )
        loop.start()
        loop.playbackStarted()
        loop.pause()
        val stops = speaker.stops
        loop.tap()
        assertTrue("the speaker is stopped", speaker.stops > stops)
        assertEquals("the page is asked to stop once", 1, stopAsked)
        assertEquals("one message, not one per step", 1, errors.size)
        assertEquals(VoiceState.Idle, loop.state.value.state)
        loop.stop()
        advanceUntilIdle()
    }

    @Test
    fun aRecordingIsNeverStartedWhileTheMicrophoneIsGivenUpByAnyPause() = runTest {
        val errors = mutableListOf<String>()
        val loop = VoiceLoop(this, FakeApi(), FakeWake(), FakeSpeaker(), FakeCue(), { 15 }, null, { error("unexpected $it") }, { errors += it }, isPaused = { true })
        loop.start()
        loop.pause()
        loop.onFrame(LOUD)
        loop.tap()
        assertEquals(VoiceState.Idle, loop.state.value.state)
        assertEquals(1, errors.size)
        loop.stop()
        advanceUntilIdle()
    }

    @Test
    fun tapWorksWithoutWakeWordAndSecondTapEndsTheRecording() = runTest {
        val api = FakeApi()
        val speaker = FakeSpeaker()
        val transcripts = mutableListOf<Spoken>()
        val loop = VoiceLoop(this, api, null, speaker, FakeCue(), { 15 }, null, { transcripts += it }, { error(it) })
        loop.tap()
        assertEquals(VoiceState.Recording, loop.state.value.state)
        repeat(20) { loop.onFrame(ROOM) }
        repeat(10) { loop.onFrame(LOUD) }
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
            override suspend fun speech(wav: ByteArray, language: String?): Spoken = throw java.io.IOException("Busy, try again")
        }
        val loop = VoiceLoop(this, api, null, FakeSpeaker(), FakeCue(), { 15 }, null, {}, { errors += it })
        loop.start()
        loop.tap()
        repeat(20) { loop.onFrame(ROOM) }
        repeat(10) { loop.onFrame(LOUD) }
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
    fun aPauseInTheMiddleNeverEndsARecording() {
        val rec = PromptRecorder(capS = 60)
        repeat(10) { assertEquals(null, rec.processFrame(LOUD)) }
        repeat(5 * 16_000 / TEST_FRAME_SAMPLES) { assertEquals("a 5 s silence is not an end", null, rec.processFrame(QUIET)) }
        repeat(10) { assertEquals(null, rec.processFrame(LOUD)) }
        val result = rec.finish(EndReason.USER_DONE)
        assertEquals(EndReason.USER_DONE, result.reason)
        assertTrue("the silence is kept in the audio", result.durationMs > 5_000)
    }

    @Test
    fun theCapEndsARecordingAndTheVoicedTimeIsCounted() {
        val rec = PromptRecorder(capS = 2)
        var end: PromptResult? = null
        repeat(100) { if (end == null) end = rec.processFrame(QUIET) }
        assertEquals(EndReason.CAP, end!!.reason)
        assertEquals(0L, end!!.voicedMs)
        val spoken = PromptRecorder(capS = 60)
        repeat(20) { spoken.processFrame(ROOM) }
        repeat(20) { spoken.processFrame(LOUD) }
        assertTrue(spoken.finish(EndReason.USER_DONE).voicedMs >= 600)
    }

    @Test
    fun tapRecordingHitsTheCapAndIsSentAsIfTapped() = runTest {
        val api = FakeApi()
        val transcripts = mutableListOf<Spoken>()
        val loop = VoiceLoop(this, api, null, FakeSpeaker(), FakeCue(), { 2 }, null, { transcripts += it }, { error(it) })
        loop.tap()
        repeat(20) { loop.onFrame(ROOM) }
        repeat(16_000 * 2 / TEST_FRAME_SAMPLES + 1) { loop.onFrame(LOUD) }
        advanceUntilIdle()
        assertEquals(1, api.speechCalls)
        assertEquals(listOf(Spoken("what is this")), transcripts)
        assertEquals(VoiceState.Idle, loop.state.value.state)
    }

    @Test
    fun wakeRecordingWithSpeechReachingTheCapIsSentAutomatically() = runTest {
        val api = FakeApi()
        val transcripts = mutableListOf<Spoken>()
        val wake = FakeWake()
        val loop = VoiceLoop(this, api, wake, FakeSpeaker(), FakeCue(), { 4 }, "en", { transcripts += it }, { error(it) })
        loop.start()
        wake.fire = true
        speechWithPauses(loop, 5)
        advanceUntilIdle()
        assertEquals("a wake capture with speech is sent at the cap without a tap", 1, api.speechCalls)
        assertEquals(listOf(Spoken("what is this")), transcripts)
        assertEquals(VoiceState.Listening, loop.state.value.state)
    }

    @Test
    fun wakeRecordingWithoutSpeechIsDiscardedSilently() = runTest {
        val api = FakeApi()
        val wake = FakeWake()
        val errors = mutableListOf<String>()
        val logs = mutableListOf<String>()
        val loop = VoiceLoop(this, api, wake, FakeSpeaker(), FakeCue(), { 2 }, "en", {}, { errors += it }, log = { logs += it })
        loop.start()
        wake.fire = true
        repeat(20) { loop.onFrame(ROOM) }
        loop.onFrame(LOUD)
        repeat(16_000 * 2 / TEST_FRAME_SAMPLES + 1) { loop.onFrame(ROOM) }
        advanceUntilIdle()
        assertEquals("no speech is not uploaded", 0, api.speechCalls)
        assertEquals("no speech shows no message", emptyList<String>(), errors)
        assertEquals(VoiceState.Listening, loop.state.value.state)
        assertTrue(logs.any { it.startsWith("capture discarded: no speech, trigger=wake, voicedMs=") })
        assertEquals(1, loop.stats.drain().falseTriggers)
        loop.stop()
    }

    @Test
    fun aShortWakeQuestionOfAboutAThirdOfASecondIsSent() = runTest {
        val api = FakeApi()
        val transcripts = mutableListOf<Spoken>()
        val wake = FakeWake()
        val loop = VoiceLoop(this, api, wake, FakeSpeaker(), FakeCue(), { 240 }, "en", { transcripts += it }, { error(it) })
        loop.start()
        wake.fire = true
        repeat(20) { loop.onFrame(ROOM) }
        repeat(11) { loop.onFrame(LOUD) }
        repeat(20) { loop.onFrame(ROOM) }
        loop.tap()
        advanceUntilIdle()
        assertEquals("a 0.35 s spoken word is sent", 1, api.speechCalls)
        assertEquals(listOf(Spoken("what is this")), transcripts)
        loop.stop()
    }

    @Test
    fun aShortWakeNoiseOfAboutATenthOfASecondIsDiscarded() = runTest {
        val api = FakeApi()
        val wake = FakeWake()
        val errors = mutableListOf<String>()
        val logs = mutableListOf<String>()
        val loop = VoiceLoop(this, api, wake, FakeSpeaker(), FakeCue(), { 240 }, "en", {}, { errors += it }, log = { logs += it })
        loop.start()
        wake.fire = true
        repeat(20) { loop.onFrame(ROOM) }
        repeat(3) { loop.onFrame(LOUD) }
        repeat(20) { loop.onFrame(ROOM) }
        loop.tap()
        advanceUntilIdle()
        assertEquals("a 0.1 s noise is not uploaded", 0, api.speechCalls)
        assertEquals("a 0.1 s noise shows no message", emptyList<String>(), errors)
        assertTrue(logs.any { it.startsWith("capture discarded: no speech, trigger=wake, voicedMs=") })
        loop.stop()
    }

    @Test
    fun wakeRecordingEndedByTheUserWithoutSpeechIsDiscardedToo() = runTest {
        val api = FakeApi()
        val wake = FakeWake()
        val loop = VoiceLoop(this, api, wake, FakeSpeaker(), FakeCue(), { 240 }, "en", {}, { error(it) })
        loop.start()
        wake.fire = true
        repeat(20) { loop.onFrame(ROOM) }
        loop.onFrame(LOUD)
        repeat(20) { loop.onFrame(ROOM) }
        loop.tap()
        advanceUntilIdle()
        assertEquals(0, api.speechCalls)
        assertEquals(VoiceState.Listening, loop.state.value.state)
        loop.stop()
    }

    @Test
    fun bargeInWithoutSpeechIsDiscardedSilently() = runTest {
        val api = FakeApi()
        val wake = FakeWake()
        val errors = mutableListOf<String>()
        val logs = mutableListOf<String>()
        val loop = VoiceLoop(this, api, wake, FakeSpeaker(), FakeCue(), { 240 }, "en", {}, { errors += it }, log = { logs += it })
        loop.start()
        loop.playbackStarted()
        wake.fire = true
        loop.onFrame(LOUD)
        advanceUntilIdle()
        repeat(16_000 * 2 / TEST_FRAME_SAMPLES + 1) { loop.onFrame(ROOM) }
        loop.tap()
        advanceUntilIdle()
        assertEquals(0, api.speechCalls)
        assertEquals(emptyList<String>(), errors)
        assertTrue(logs.any { it.startsWith("capture discarded: no speech, trigger=barge-in, voicedMs=") })
        loop.stop()
    }

    @Test
    fun aWakeRecordingWithSpeechEndingAtTheTimeoutIsSentAutomatically() = runTest {
        val api = FakeApi()
        val wake = FakeWake()
        val loop = VoiceLoop(this, api, wake, FakeSpeaker(), FakeCue(), { 240 }, "en", {}, { error(it) }, promptTimeoutS = { 4 })
        loop.start()
        wake.fire = true
        speechWithPauses(loop, 5)
        advanceUntilIdle()
        assertEquals("a wake capture at the timeout is sent, not kept", 1, api.speechCalls)
        assertEquals(0, loop.state.value.timeoutS)
    }

    @Test
    fun aTapRecordingEndsAtThePromptTimeoutAndIsSent() = runTest {
        val api = FakeApi()
        val transcripts = mutableListOf<Spoken>()
        val loop = VoiceLoop(this, api, null, FakeSpeaker(), FakeCue(), { 240 }, null, { transcripts += it }, { error(it) }, promptTimeoutS = { 2 })
        loop.tap()
        assertEquals(2, loop.state.value.timeoutS)
        repeat(20) { loop.onFrame(ROOM) }
        repeat(16_000 * 2 / TEST_FRAME_SAMPLES + 1) { loop.onFrame(LOUD) }
        advanceUntilIdle()
        assertEquals("a timeout sends the recording as if tapped", 1, api.speechCalls)
        assertEquals(0, loop.state.value.timeoutS)
    }

    @Test
    fun zeroTimeoutNeverEndsATapRecordingAndShowsNoLimit() = runTest {
        val api = FakeApi()
        val loop = VoiceLoop(this, api, null, FakeSpeaker(), FakeCue(), { 240 }, null, {}, { error(it) }, promptTimeoutS = { 0 })
        loop.tap()
        repeat(20) { loop.onFrame(ROOM) }
        repeat(16_000 * 10 / TEST_FRAME_SAMPLES) { loop.onFrame(LOUD) }
        advanceUntilIdle()
        assertEquals(VoiceState.Recording, loop.state.value.state)
        assertEquals(0, loop.state.value.timeoutS)
        assertEquals(0, api.speechCalls)
    }

    @Test
    fun theCapStillWinsOverAnyLongerTimeout() = runTest {
        val api = FakeApi()
        val loop = VoiceLoop(this, api, null, FakeSpeaker(), FakeCue(), { 2 }, null, {}, { error(it) }, promptTimeoutS = { 60 })
        loop.tap()
        assertEquals(2, loop.state.value.timeoutS)
        repeat(20) { loop.onFrame(ROOM) }
        repeat(16_000 * 2 / TEST_FRAME_SAMPLES + 1) { loop.onFrame(LOUD) }
        advanceUntilIdle()
        assertEquals(1, api.speechCalls)
    }

    @Test
    fun aCancelledWakeRecordingIsNeverSent() = runTest {
        val api = FakeApi()
        val wake = FakeWake()
        val loop = VoiceLoop(this, api, wake, FakeSpeaker(), FakeCue(), { 240 }, "en", {}, { error(it) })
        loop.start()
        wake.fire = true
        repeat(20) { loop.onFrame(ROOM) }
        loop.onFrame(LOUD)
        repeat(20) { loop.onFrame(LOUD) }
        loop.cancelPrompt()
        advanceUntilIdle()
        assertEquals(VoiceState.Listening, loop.state.value.state)
        assertEquals(0, api.speechCalls)
        assertEquals(1, loop.stats.drain().falseTriggers)
    }

    @Test
    fun aTapRecordingAtTheCapIsSentAsIfTapped() = runTest {
        val api = FakeApi()
        val transcripts = mutableListOf<Spoken>()
        val loop = VoiceLoop(this, api, null, FakeSpeaker(), FakeCue(), { 2 }, null, { transcripts += it }, { error(it) })
        loop.tap()
        repeat(20) { loop.onFrame(ROOM) }
        repeat(16_000 * 2 / TEST_FRAME_SAMPLES + 1) { loop.onFrame(LOUD) }
        advanceUntilIdle()
        assertEquals(1, api.speechCalls)
        assertEquals(listOf(Spoken("what is this")), transcripts)
        assertEquals(VoiceState.Idle, loop.state.value.state)
        loop.stop()
    }

    @Test
    fun stoppingTheLoopClearsACaptureInProgress() = runTest {
        val api = FakeApi()
        val wake = FakeWake()
        val loop = VoiceLoop(this, api, wake, FakeSpeaker(), FakeCue(), { 240 }, "en", {}, { error(it) })
        loop.start()
        wake.fire = true
        repeat(20) { loop.onFrame(ROOM) }
        loop.onFrame(LOUD)
        repeat(20) { loop.onFrame(LOUD) }
        loop.stop()
        val restarted = VoiceLoop(this, api, FakeWake(), FakeSpeaker(), FakeCue(), { 240 }, "en", {}, { error(it) })
        restarted.start()
        advanceUntilIdle()
        assertEquals(VoiceState.Listening, restarted.state.value.state)
        assertEquals(0, api.speechCalls)
        restarted.stop()
    }

    @Test
    fun theWakeDetectorUsesTheBargeInThresholdWhileTheAppPlaysInAnyState() = runTest {
        val wake = FakeWake()
        val loop = VoiceLoop(this, FakeApi(), wake, FakeSpeaker(), FakeCue(), { 15 }, "en", {}, { error(it) })
        loop.start()
        assertEquals(VoiceState.Listening, loop.state.value.state)
        assertFalse(wake.bargeOn)
        loop.playbackStarted()
        assertTrue("the app plays while the loop listens: barge-in threshold", wake.bargeOn)
        loop.playbackEnded()
        testScheduler.advanceTimeBy(PLAYBACK_HOLD_OFF_MS + 1)
        testScheduler.runCurrent()
        assertFalse(wake.bargeOn)
        loop.stop()
    }

    @Test
    fun aSecondTapSendsTheRecordingAndTheTranscriptArrives() = runTest {
        val api = FakeApi()
        val transcripts = mutableListOf<Spoken>()
        val loop = VoiceLoop(this, api, null, FakeSpeaker(), FakeCue(), { 240 }, null, { transcripts += it }, { error(it) })
        loop.tap()
        repeat(20) { loop.onFrame(ROOM) }
        repeat(10) { loop.onFrame(LOUD) }
        repeat(100) { loop.onFrame(QUIET) }
        assertEquals("nothing is sent while the user has not ended it", 0, api.speechCalls)
        assertEquals(VoiceState.Recording, loop.state.value.state)
        loop.tap()
        advanceUntilIdle()
        assertEquals(1, api.speechCalls)
        assertEquals(listOf(Spoken("what is this")), transcripts)
    }

    @Test
    fun aRecordingWithNoVoiceIsNotSentAndSaysNothingHeard() = runTest {
        val api = FakeApi()
        val errors = mutableListOf<String>()
        val loop = VoiceLoop(this, api, null, FakeSpeaker(), FakeCue(), { 240 }, null, {}, { errors += it })
        loop.tap()
        repeat(20) { loop.onFrame(ROOM) }
        repeat(200) { loop.onFrame(QUIET) }
        loop.tap()
        advanceUntilIdle()
        assertEquals(0, api.speechCalls)
        assertEquals(1, errors.size)
        assertTrue(errors.single().startsWith("I didn't hear words. Level "))
        assertEquals(VoiceState.Idle, loop.state.value.state)
    }

    @Test
    fun aSecondWakePhraseEndsAWakeRecordingAndTheLastSecondsAreCut() = runTest {
        val wavs = mutableListOf<ByteArray>()
        val api = object : PhoneApi by FakeApi() {
            override suspend fun speech(wav: ByteArray, language: String?): Spoken {
                wavs += wav
                return Spoken("a question")
            }
        }
        val wake = FakeWake()
        val loop = VoiceLoop(this, api, wake, FakeSpeaker(), FakeCue(), { 240 }, "en", {}, { error(it) })
        loop.start()
        wake.fire = true
        loop.onFrame(LOUD)
        repeat(30) { loop.onFrame(ROOM) }
        repeat(125) { loop.onFrame(LOUD) }
        wake.fire = true
        loop.onFrame(LOUD)
        advanceUntilIdle()
        assertEquals(1, wavs.size)
        val samples = (1 + 30 + 125) * TEST_FRAME_SAMPLES - 1500 * 16
        assertEquals("every frame up to the wake phrase, minus its last 1.5 s", 44 + 2 * samples, wavs[0].size)
    }

    @Test
    fun wakeHitsWithinTheFirstThreeSecondsAreIgnored() = runTest {
        val wake = FakeWake()
        val api = FakeApi()
        val loop = VoiceLoop(this, api, wake, FakeSpeaker(), FakeCue(), { 240 }, "en", {}, { error(it) })
        loop.start()
        wake.fire = true
        loop.onFrame(LOUD)
        repeat(30) {
            wake.fire = true
            loop.onFrame(LOUD)
        }
        repeat(30) { loop.onFrame(ROOM) }
        assertEquals("the start phrase itself does not end it", VoiceState.Recording, loop.state.value.state)
        repeat(70) { loop.onFrame(LOUD) }
        assertEquals(VoiceState.Recording, loop.state.value.state)
        wake.fire = true
        loop.onFrame(LOUD)
        advanceUntilIdle()
        assertEquals("a hit after the first 3 s ends it", 1, api.speechCalls)
    }

    @Test
    fun aTapRecordingIsNotEndedByTheWakeWord() = runTest {
        val wake = FakeWake()
        val api = FakeApi()
        val loop = VoiceLoop(this, api, wake, FakeSpeaker(), FakeCue(), { 240 }, "en", {}, { error(it) })
        loop.start()
        loop.tap()
        repeat(20) { loop.onFrame(ROOM) }
        repeat(16_000 * 5 / TEST_FRAME_SAMPLES) { loop.onFrame(LOUD) }
        wake.fire = true
        repeat(20) { loop.onFrame(ROOM) }
        loop.onFrame(LOUD)
        assertEquals("the wake word does not stop a tap recording", VoiceState.Recording, loop.state.value.state)
        assertEquals(0, api.speechCalls)
        loop.stop()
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
        repeat(20) { loop.onFrame(ROOM) }
        repeat(3) { loop.onFrame(LOUD) }
        loop.cancelPrompt()
        advanceUntilIdle()
        assertEquals(VoiceState.Idle, loop.state.value.state)
        assertEquals(0, api.speechCalls)
    }

    @Test
    fun playbackIsSpeakingAndTheRecorderStaysOffWhileTheWakeWordListensThrough() = runTest {
        val api = FakeApi()
        val wake = FakeWake()
        val loop = VoiceLoop(this, api, wake, FakeSpeaker(), FakeCue(), { 15 }, "en", {}, { error(it) })
        loop.start()
        loop.playbackStarted()
        assertEquals(VoiceState.Speaking, loop.state.value.state)
        assertTrue("barge-in threshold on while the app speaks", wake.bargeOn)
        repeat(100) { loop.onFrame(LOUD) }
        assertEquals("no recording over the app's voice", VoiceState.Speaking, loop.state.value.state)
        assertEquals("the detector hears the frames", 100, wake.detected)
        testScheduler.runCurrent()
        assertEquals(0, api.speechCalls)
        loop.playbackEnded()
        testScheduler.advanceTimeBy(PLAYBACK_HOLD_OFF_MS + 1)
        testScheduler.runCurrent()
        assertEquals(VoiceState.Listening, loop.state.value.state)
        assertFalse(wake.bargeOn)
    }

    @Test
    fun aWakeWordWhileTheAppSpeaksStopsPlaybackAndStartsAPrompt() = runTest {
        val wake = FakeWake()
        val speaker = FakeSpeaker()
        var stopAsked = 0
        val loop = VoiceLoop(this, FakeApi(), wake, speaker, FakeCue(), { 15 }, "en", {}, { error(it) }, { stopAsked++ })
        loop.start()
        loop.playbackStarted()
        val stops = speaker.stops
        wake.fire = true
        repeat(20) { loop.onFrame(ROOM) }
        loop.onFrame(LOUD)
        assertTrue(speaker.stops > stops)
        assertEquals(1, stopAsked)
        assertEquals("waits for the page to confirm the stop", VoiceState.Speaking, loop.state.value.state)
        loop.playbackEnded()
        assertEquals(VoiceState.Recording, loop.state.value.state)
        val counts = loop.stats.drain()
        assertEquals("a barge-in is counted apart from the per-hour triggers", 0, counts.triggers)
        assertEquals(1, counts.bargeInTriggers)
        loop.cancelPrompt()
        val after = loop.stats.drain()
        assertEquals("a cancelled barge-in prompt is not a false trigger of the listening hour", 0, after.falseTriggers)
        assertEquals(1, after.bargeInFalseTriggers)
        loop.stop()
    }

    @Test
    fun theAppDucksItsVolumeOnlyWhileItSpeaksWithAWakeWord() = runTest {
        val ducks = mutableListOf<Boolean>()
        val speaker = FakeSpeaker()
        val loop = VoiceLoop(this, FakeApi(), FakeWake(), speaker, FakeCue(), { 15 }, "en", {}, { error(it) }, onDuck = { ducks += it })
        loop.start()
        loop.playbackStarted()
        assertEquals(listOf(true), ducks)
        assertEquals(BARGE_IN_DUCK_VOLUME, speaker.lastVolume, 0f)
        loop.playbackEnded()
        testScheduler.advanceTimeBy(PLAYBACK_HOLD_OFF_MS + 1)
        testScheduler.runCurrent()
        assertEquals(listOf(true, false), ducks)
        assertEquals(1f, speaker.lastVolume, 0f)
        loop.stop()
        val quiet = mutableListOf<Boolean>()
        val none = VoiceLoop(this, FakeApi(), null, FakeSpeaker(), FakeCue(), { 15 }, null, {}, { error(it) }, onDuck = { quiet += it })
        none.start()
        none.playbackStarted()
        assertTrue("no wake word, no barge-in, nothing to duck for", quiet.isEmpty())
    }

    @Test
    fun pausingWhileTheAppSpeaksRestoresTheDuckedVolume() = runTest {
        val ducks = mutableListOf<Boolean>()
        val speaker = FakeSpeaker()
        val loop = VoiceLoop(this, FakeApi(), FakeWake(), speaker, FakeCue(), { 15 }, "en", {}, { error(it) }, onDuck = { ducks += it })
        loop.start()
        loop.playbackStarted()
        assertEquals(BARGE_IN_DUCK_VOLUME, speaker.lastVolume, 0f)
        loop.pause()
        assertEquals("a paused loop leaves Speaking, so the page volume is restored", listOf(true, false), ducks)
        assertEquals(1f, speaker.lastVolume, 0f)
        loop.playbackEnded()
        loop.stop()
    }

    @Test
    fun stoppingWhileTheAppSpeaksRestoresTheDuckedVolume() = runTest {
        val ducks = mutableListOf<Boolean>()
        val speaker = FakeSpeaker()
        val loop = VoiceLoop(this, FakeApi(), FakeWake(), speaker, FakeCue(), { 15 }, "en", {}, { error(it) }, onDuck = { ducks += it })
        loop.start()
        loop.playbackStarted()
        loop.stop()
        assertEquals(listOf(true, false), ducks)
        assertEquals(1f, speaker.lastVolume, 0f)
    }

    @Test
    fun aTooLargeUploadShowsTheShorterQuestionMessageWithoutADraft() = runTest {
        val api = object : PhoneApi by FakeApi() {
            var calls = 0
            override suspend fun speech(wav: ByteArray, language: String?): Spoken {
                calls++
                if (calls == 1) throw dev.utubot.phone.net.ApiException(413, "too large")
                return Spoken("what is this film")
            }
        }
        val transcripts = mutableListOf<Spoken>()
        val errors = mutableListOf<String>()
        val loop = VoiceLoop(this, api, null, FakeSpeaker(), FakeCue(), { 60 }, null, { transcripts += it }, { errors += it })
        loop.tap()
        repeat(20) { loop.onFrame(ROOM) }
        repeat(10) { loop.onFrame(LOUD) }
        loop.tap()
        advanceUntilIdle()
        assertEquals("the failed upload is not sent to the answer", emptyList<Spoken>(), transcripts)
        assertEquals(VoiceState.Idle, loop.state.value.state)
        assertEquals(listOf(TOO_LONG_TEXT), errors)
        loop.tap()
        repeat(20) { loop.onFrame(ROOM) }
        repeat(10) { loop.onFrame(LOUD) }
        loop.tap()
        advanceUntilIdle()
        assertEquals(listOf(Spoken("what is this film")), transcripts)
        loop.stop()
    }

    @Test
    fun aTapCaptureMarksItsOnsetAsTap() = runTest {
        var clock = 1_000L
        val mark = OnsetMark { clock }
        val transcripts = mutableListOf<Spoken>()
        val onsets = mutableListOf<Onset?>()
        val loop = VoiceLoop(
            this, FakeApi(), null, FakeSpeaker(), FakeCue(), { 15 }, null,
            { transcripts += it; onsets += mark.take() }, { error(it) },
            onsetMark = mark,
        )
        loop.tap()
        clock = 2_000L
        repeat(20) { loop.onFrame(ROOM) }
        repeat(10) { loop.onFrame(LOUD) }
        loop.tap()
        advanceUntilIdle()
        assertEquals(listOf(Spoken("what is this")), transcripts)
        assertEquals(Onset(1_000L, "tap"), onsets.single())
        loop.stop()
    }

    @Test
    fun aWakeCaptureMarksItsOnsetBeforeThePhraseStarted() = runTest {
        var clock = 10_000L
        val wakeMark = OnsetMark { clock }
        val tapMark = OnsetMark { clock }
        val wakeOnsets = mutableListOf<Onset?>()
        val tapOnsets = mutableListOf<Onset?>()
        val wake = FakeWake()
        val wakeLoop = VoiceLoop(
            this, FakeApi(), wake, FakeSpeaker(), FakeCue(), { 15 }, "en",
            { wakeOnsets += wakeMark.take() }, { error(it) },
            onsetMark = wakeMark,
        )
        wakeLoop.start()
        wake.fire = true
        wakeLoop.onFrame(QUIET)
        repeat(20) { wakeLoop.onFrame(ROOM) }
        repeat(16_000 * 2 / TEST_FRAME_SAMPLES + 1) { wakeLoop.onFrame(LOUD) }
        wakeLoop.tap()
        advanceUntilIdle()
        wakeLoop.stop()
        assertEquals("wake", wakeOnsets.single()!!.source)

        val tapLoop = VoiceLoop(
            this, FakeApi(), null, FakeSpeaker(), FakeCue(), { 15 }, null,
            { tapOnsets += tapMark.take() }, { error(it) },
            onsetMark = tapMark,
        )
        tapLoop.tap()
        repeat(20) { tapLoop.onFrame(ROOM) }
        repeat(10) { tapLoop.onFrame(LOUD) }
        tapLoop.tap()
        advanceUntilIdle()
        tapLoop.stop()
        assertEquals("tap", tapOnsets.single()!!.source)
        assertTrue(
            "a wake onset is the phrase length earlier than a tap at the same moment",
            wakeOnsets.single()!!.agoMs >= tapOnsets.single()!!.agoMs + WAKE_PHRASE_TRIM_MS,
        )
    }

    @Test
    fun aCaptureStartLogsItsTriggerSource() = runTest {
        val logs = mutableListOf<String>()
        val wake = FakeWake()
        val loop = VoiceLoop(this, FakeApi(), wake, FakeSpeaker(), FakeCue(), { 15 }, "en", {}, { error(it) }, log = { logs += it })
        loop.start()
        loop.playbackStarted()
        loop.tap()
        testScheduler.advanceTimeBy(STOP_WAIT_MS + 1)
        testScheduler.runCurrent()
        assertTrue("the trigger is logged on every capture start", logs.any { it.startsWith("capture start trigger=tap") })
        loop.cancelPrompt()
        loop.stop()
    }

    @Test
    fun aTranscriptThatRepeatsWhatTheAppSaidIsDropped() = runTest {
        var now = 1_000L
        val api = FakeApi().apply { speechText = "The film is about a lighthouse keeper" }
        val transcripts = mutableListOf<Spoken>()
        val wake = FakeWake()
        val notices = mutableListOf<String>()
        val loop = VoiceLoop(this, api, wake, FakeSpeaker(), FakeCue(), { 15 }, "en", { transcripts += it }, { notices += it }, echo = SpokenEcho { now })
        loop.start()
        loop.spoke("The film is about a lighthouse keeper.")
        wake.fire = true
        repeat(20) { loop.onFrame(ROOM) }
        loop.onFrame(LOUD)
        speakLongAndFall(loop)
        advanceUntilIdle()
        assertTrue("the echo is not a question", transcripts.isEmpty())
        assertEquals(listOf(ECHO_HINT), notices)
        assertEquals(1, loop.stats.drain().falseTriggers)
        now += ECHO_WINDOW_MS + 1
        wake.fire = true
        repeat(20) { loop.onFrame(ROOM) }
        loop.onFrame(LOUD)
        speakLongAndFall(loop)
        advanceUntilIdle()
        assertEquals("after the window the same words are a question", 1, transcripts.size)
        loop.stop()
    }

    @Test
    fun pushToTalkIsNeverFilteredAndShortTranscriptsNeitherBy() = runTest {
        val api = FakeApi().apply { speechText = "The film is about a lighthouse keeper" }
        val transcripts = mutableListOf<Spoken>()
        val wake = FakeWake()
        val loop = VoiceLoop(this, api, wake, FakeSpeaker(), FakeCue(), { 15 }, "en", { transcripts += it }, { error(it) })
        loop.start()
        loop.spoke("The film is about a lighthouse keeper.")
        loop.tap()
        speakAndFall(loop)
        advanceUntilIdle()
        assertEquals("a tap is the user's own question, whatever it sounds like", 1, transcripts.size)
        loop.spoke("yes please do")
        api.speechText = "yes please do"
        wake.fire = true
        repeat(20) { loop.onFrame(ROOM) }
        loop.onFrame(LOUD)
        speakLongAndFall(loop)
        advanceUntilIdle()
        assertEquals("three words are too few to call an echo", 2, transcripts.size)
        loop.stop()
    }

    @Test
    fun anInterruptedPlaybackLeavesNoBargeInOrDuckBehind() = runTest {
        val wake = FakeWake()
        val speaker = FakeSpeaker()
        val ducks = mutableListOf<Boolean>()
        val loop = VoiceLoop(this, FakeApi(), wake, speaker, FakeCue(), { 15 }, "en", {}, { error(it) }, onDuck = { ducks += it })
        loop.start()
        loop.playbackStarted()
        assertTrue(wake.bargeOn)
        assertEquals(BARGE_IN_DUCK_VOLUME, speaker.lastVolume, 0f)
        wake.fire = true
        repeat(20) { loop.onFrame(ROOM) }
        loop.onFrame(LOUD)
        loop.playbackEnded()
        assertEquals(VoiceState.Recording, loop.state.value.state)
        assertFalse("recording is not Speaking: the threshold is back to normal", wake.bargeOn)
        assertEquals("and the volume is back", 1f, speaker.lastVolume, 0f)
        assertEquals(listOf(true, false), ducks)
        loop.cancelPrompt()
        assertEquals(VoiceState.Listening, loop.state.value.state)
        assertFalse(wake.bargeOn)
        assertEquals(1f, speaker.lastVolume, 0f)
        loop.stop()
    }

    @Test
    fun aTapDuringPlaybackAlsoRestoresTheVolume() = runTest {
        val wake = FakeWake()
        val speaker = FakeSpeaker()
        val loop = VoiceLoop(this, FakeApi(), wake, speaker, FakeCue(), { 15 }, "en", {}, { error(it) })
        loop.start()
        loop.playbackStarted()
        loop.tap()
        loop.playbackEnded()
        assertEquals(VoiceState.Recording, loop.state.value.state)
        assertFalse(wake.bargeOn)
        assertEquals(1f, speaker.lastVolume, 0f)
        loop.cancelPrompt()
        loop.stop()
    }

    @Test
    fun theDetectorKeepsHearingWhileARecordingAndATranscriptionRun() = runTest {
        val wake = FakeWake()
        val loop = VoiceLoop(this, FakeApi(), wake, FakeSpeaker(), FakeCue(), { 15 }, "en", {}, { error(it) })
        loop.start()
        wake.fire = true
        loop.onFrame(LOUD)
        repeat(3) { loop.onFrame(LOUD) }
        assertEquals("the frame that started it and the three after go to the detector", 4, wake.detected)
        loop.stop()
    }

    @Test
    fun theWakeWordIsDeafForAMomentAfterThePlaybackEnded() = runTest {
        val wake = FakeWake()
        val loop = VoiceLoop(this, FakeApi(), wake, FakeSpeaker(), FakeCue(), { 15 }, "en", {}, { error(it) })
        loop.start()
        loop.playbackStarted()
        loop.playbackEnded()
        wake.fire = true
        repeat(20) { loop.onFrame(ROOM) }
        loop.onFrame(LOUD)
        assertEquals("the tail of the app's voice is not scored", VoiceState.Speaking, loop.state.value.state)
        assertEquals(0, wake.detected)
        testScheduler.advanceTimeBy(PLAYBACK_HOLD_OFF_MS - 1)
        testScheduler.runCurrent()
        assertEquals(VoiceState.Speaking, loop.state.value.state)
        testScheduler.advanceTimeBy(2)
        testScheduler.runCurrent()
        assertEquals(VoiceState.Listening, loop.state.value.state)
        repeat(20) { loop.onFrame(ROOM) }
        loop.onFrame(LOUD)
        assertEquals(VoiceState.Recording, loop.state.value.state)
        loop.stop()
    }

    @Test
    fun newPlaybackDuringTheHoldOffKeepsTheLoopSpeaking() = runTest {
        val loop = VoiceLoop(this, FakeApi(), FakeWake(), FakeSpeaker(), FakeCue(), { 15 }, "en", {}, { error(it) })
        loop.start()
        loop.playbackStarted()
        loop.playbackEnded()
        loop.playbackStarted()
        testScheduler.advanceTimeBy(PLAYBACK_HOLD_OFF_MS * 3)
        testScheduler.runCurrent()
        assertEquals(VoiceState.Speaking, loop.state.value.state)
        loop.stop()
    }

    @Test
    fun everyEntryToListeningResetsTheDetector() = runTest {
        val wake = FakeWake()
        val loop = VoiceLoop(this, FakeApi(), wake, FakeSpeaker(), FakeCue(), { 15 }, "en", {}, { error(it) })
        loop.start()
        assertEquals("start", 1, wake.resets)
        wake.fire = true
        repeat(20) { loop.onFrame(ROOM) }
        loop.onFrame(LOUD)
        assertEquals(VoiceState.Recording, loop.state.value.state)
        loop.cancelPrompt()
        assertEquals(VoiceState.Listening, loop.state.value.state)
        assertEquals("after a cancelled recording", 2, wake.resets)
        wake.fire = true
        repeat(20) { loop.onFrame(ROOM) }
        loop.onFrame(LOUD)
        speakLongAndFall(loop)
        advanceUntilIdle()
        assertEquals("after a transcribed turn", 3, wake.resets)
        loop.playbackStarted()
        assertEquals("the detector's buffers are kept when playback starts", 3, wake.resets)
        loop.playbackEnded()
        testScheduler.advanceTimeBy(PLAYBACK_HOLD_OFF_MS + 1)
        testScheduler.runCurrent()
        assertEquals("after playback", 4, wake.resets)
        loop.stop()
    }

    @Test
    fun listeningTimeAndTriggersAreCountedAndFalseOnesToo() = runTest {
        val api = FakeApi()
        val wake = FakeWake()
        val loop = VoiceLoop(this, api, wake, FakeSpeaker(), FakeCue(), { 15 }, "en", {}, {})
        loop.start()
        repeat(31) { loop.onFrame(QUIET) }
        wake.fire = true
        loop.onFrame(QUIET)
        loop.cancelPrompt()
        wake.fire = true
        loop.onFrame(QUIET)
        api.speechText = ""
        speakLongAndFall(loop)
        advanceUntilIdle()
        wake.fire = true
        loop.onFrame(QUIET)
        api.speechText = "real question"
        speakLongAndFall(loop)
        advanceUntilIdle()
        loop.tap()
        speakAndFall(loop)
        advanceUntilIdle()
        val counts = loop.stats.drain(7)
        assertEquals(3, counts.triggers)
        assertEquals("a cancelled prompt and an empty transcript", 2, counts.falseTriggers)
        assertEquals(7, counts.overruns)
        assertEquals("34 frames of 512 samples while listening", 34 * 512 * 1000L / 16_000, counts.listeningMs)
        loop.stop()
    }

    @Test
    fun aWakeRecordingWithNoSpeechHeardIsAFalseTriggerToo() = runTest {
        val api = object : PhoneApi by FakeApi() {
            override suspend fun speech(wav: ByteArray, language: String?): Spoken =
                throw dev.utubot.phone.net.ApiException(200, dev.utubot.phone.net.NO_SPEECH_MESSAGE)
        }
        val wake = FakeWake()
        val errors = mutableListOf<String>()
        val loop = VoiceLoop(this, api, wake, FakeSpeaker(), FakeCue(), { 5 }, "en", {}, { errors += it })
        loop.start()
        wake.fire = true
        speechWithPauses(loop, 3)
        advanceUntilIdle()
        assertEquals(1, loop.stats.drain().falseTriggers)
        assertEquals(1, errors.size)
        loop.stop()
    }

    @Test
    fun theAudioBeforeATriggerIsHandedOverOnlyWhenAskedFor() = runTest {
        val wake = FakeWake()
        val clips = mutableListOf<ShortArray>()
        val loop = VoiceLoop(this, FakeApi(), wake, FakeSpeaker(), FakeCue(), { 15 }, "en", {}, {}, onTriggerAudio = { clips += it })
        loop.start()
        repeat(200) { loop.onFrame(ShortArray(TEST_FRAME_SAMPLES) { 1 }) }
        wake.fire = true
        loop.onFrame(ShortArray(TEST_FRAME_SAMPLES) { 2 })
        assertEquals(1, clips.size)
        assertEquals(TRIGGER_CLIP_SECONDS * 16_000, clips[0].size)
        assertEquals(2, clips[0].last().toInt())
        loop.stop()
    }

    @Test
    fun theStatusCarriesThePhraseOnlyWithAWakeWord() = runTest {
        val with = VoiceLoop(this, FakeApi(), FakeWake(), FakeSpeaker(), FakeCue(), { 15 }, "en", {}, {}, wakePhrase = "hey jarvis")
        val without = VoiceLoop(this, FakeApi(), null, FakeSpeaker(), FakeCue(), { 15 }, "en", {}, {}, wakePhrase = "hey jarvis")
        assertEquals("hey jarvis", with.state.value.wakePhrase)
        assertEquals("", without.state.value.wakePhrase)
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
        repeat(20) { loop.onFrame(ROOM) }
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
        repeat(20) { loop.onFrame(ROOM) }
        repeat(10) { loop.onFrame(LOUD) }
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
        repeat(20) { loop.onFrame(ROOM) }
        repeat(62) { loop.onFrame(if (it % 2 == 0) LOUD else QUIET) }
        assertTrue(levels.any { it in 1..LEVEL_STEPS })
        assertTrue("about two seconds of frames gave ${levels.size} updates", levels.size <= 22)
        loop.stop()
    }
}
