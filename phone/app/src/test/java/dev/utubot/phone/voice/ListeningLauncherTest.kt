package dev.utubot.phone.voice

import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

internal class FakeVoiceControl(override var running: Boolean = false) : VoiceControl {
    var starts = 0
    var stops = 0
    override fun start() {
        starts++
        running = true
    }
    override fun stopWakeWord() {
        stops++
        running = false
    }
}

class ListeningLauncherTest {
    @Test
    fun startsOnlyWhenPairedWithWakeOnMicGrantedAndNotRunning() {
        for (paired in listOf(false, true)) {
            for (wake in listOf(false, true)) {
                for (mic in listOf(false, true)) {
                    for (running in listOf(false, true)) {
                        val expected = paired && wake && mic && !running
                        assertEquals(
                            "paired=$paired wake=$wake mic=$mic running=$running",
                            expected,
                            ListeningLauncher.shouldStart(paired, wake, mic, running),
                        )
                    }
                }
            }
        }
    }

    @Test
    fun aMissingPermissionNeverStarts() {
        assertFalse(ListeningLauncher.shouldStart(paired = true, wakeEnabled = true, micGranted = false, alreadyRunning = false))
    }

    @Test
    fun aRunningServiceIsNotStartedAgain() {
        assertFalse(ListeningLauncher.shouldStart(paired = true, wakeEnabled = true, micGranted = true, alreadyRunning = true))
    }

    @Test
    fun syncStartsOnceAndNeverTwice() {
        val voice = FakeVoiceControl()
        val controller = ListeningController(voice)
        controller.sync(paired = true, wakeEnabled = true, micGranted = true)
        controller.sync(paired = true, wakeEnabled = true, micGranted = true)
        assertEquals(1, voice.starts)
    }

    @Test
    fun syncWithDeniedPermissionDoesNotStartAgain() {
        val voice = FakeVoiceControl()
        val controller = ListeningController(voice)
        repeat(5) { controller.sync(paired = true, wakeEnabled = true, micGranted = false) }
        assertEquals(0, voice.starts)
    }

    @Test
    fun turningWakeOnStartsAndOffStopsThroughTheControl() {
        val voice = FakeVoiceControl()
        val controller = ListeningController(voice)
        controller.wakeToggled(wakeEnabled = true, paired = true, micGranted = true)
        assertEquals(1, voice.starts)
        controller.wakeToggled(wakeEnabled = false, paired = true, micGranted = true)
        assertEquals(1, voice.stops)
    }

    @Test
    fun turningWakeOffWhileNotRunningDoesNothing() {
        val voice = FakeVoiceControl(running = false)
        ListeningController(voice).wakeToggled(wakeEnabled = false, paired = true, micGranted = true)
        assertEquals(0, voice.stops)
    }

    @Test
    fun turningWakeOnWithoutPermissionDoesNotStart() {
        val voice = FakeVoiceControl()
        ListeningController(voice).wakeToggled(wakeEnabled = true, paired = true, micGranted = false)
        assertEquals(0, voice.starts)
    }
}

@OptIn(ExperimentalCoroutinesApi::class)
class VoiceLoopRestTest {
    @Test
    fun aFinishedCaptureReturnsToListening() = runTest {
        val loop = VoiceLoop(this, FakeApi(), FakeWake(), FakeSpeaker(), FakeCue(), { 15 }, null, {}, { error(it) })
        loop.start()
        loop.tap()
        repeat(20) { loop.onFrame(ROOM) }
        repeat(10) { loop.onFrame(LOUD) }
        loop.tap()
        advanceUntilIdle()
        assertEquals(VoiceState.Listening, loop.state.value.state)
        assertTrue(loop.state.value.wakeActive)
    }

    @Test
    fun aCancelledCaptureReturnsToListening() = runTest {
        val loop = VoiceLoop(this, FakeApi(), FakeWake(), FakeSpeaker(), FakeCue(), { 15 }, null, {}, { error(it) })
        loop.start()
        loop.tap()
        repeat(20) { loop.onFrame(ROOM) }
        repeat(3) { loop.onFrame(LOUD) }
        loop.cancelPrompt()
        advanceUntilIdle()
        assertEquals(VoiceState.Listening, loop.state.value.state)
    }

    @Test
    fun aCaptureEndedByTheWakeWordReturnsToListening() = runTest {
        val wake = FakeWake()
        val loop = VoiceLoop(this, FakeApi(), wake, FakeSpeaker(), FakeCue(), { 15 }, null, {}, { error(it) })
        loop.start()
        loop.tap()
        repeat(20) { loop.onFrame(ROOM) }
        repeat(10) { loop.onFrame(LOUD) }
        loop.tap()
        advanceUntilIdle()
        assertEquals(VoiceState.Listening, loop.state.value.state)
    }
}
