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
    var keeps = 0
    var wakes = 0

    /** The stored wake word setting the service opens with. */
    var wakeSetting = true

    /** What the service listens for now: it opens only when the wake word runs, which the stand forces on with the setting off. */
    var listens = false

    /** Models the service: a capture the user started survives a stop, which then waits for the capture's end. */
    var capturing = false
    var stopWhenIdle = false

    override fun start() {
        starts++
        listens = effectiveWakeOn(wakeSetting, VoiceHub.standOn)
        running = listens
    }
    override fun wake() {
        wakes++
        listens = effectiveWakeOn(wakeSetting, VoiceHub.standOn)
        running = listens
    }
    override fun stopWakeWord() {
        stops++
        listens = false
        if (capturing) stopWhenIdle = true else running = false
    }
    override fun keepWakeWord() {
        keeps++
        stopWhenIdle = false
    }
}

class ListeningLauncherTest {
    private data class State(
        val paired: Boolean,
        val wakeEnabled: Boolean,
        val micGranted: Boolean,
        val alreadyRunning: Boolean,
        val appVisible: Boolean,
    )

    private val flags = listOf(false, true)
    private val states: List<State> = flags.flatMap { paired ->
        flags.flatMap { wakeEnabled ->
            flags.flatMap { micGranted ->
                flags.flatMap { alreadyRunning -> flags.map { appVisible -> State(paired, wakeEnabled, micGranted, alreadyRunning, appVisible) } }
            }
        }
    }

    @Test
    fun theStartRuleIsTheOldOnePlusTheScope() {
        states.forEach { state ->
            ListenScope.entries.forEach { scope ->
                val expected = state.paired && state.wakeEnabled && state.micGranted && !state.alreadyRunning &&
                    (scope == ListenScope.Always || state.appVisible)
                assertEquals("$state scope=$scope", expected, start(state, scope))
            }
        }
    }

    @Test
    fun alwaysGivesTheOldAnswersForEveryRow() {
        states.forEach { state ->
            val old = state.paired && state.wakeEnabled && state.micGranted && !state.alreadyRunning
            assertEquals("$state", old, start(state, ListenScope.Always))
        }
    }

    @Test
    fun foregroundOnlyOffScreenNeverStartsAndAlwaysStops() {
        states.forEach { state ->
            assertFalse("$state", start(state.copy(appVisible = false), ListenScope.ForegroundOnly))
            assertEquals("$state", state.alreadyRunning, ListeningLauncher.shouldStop(state.alreadyRunning, false, ListenScope.ForegroundOnly))
        }
    }

    @Test
    fun theStopRuleNeedsARunningServiceTheScopeAndNoScreen() {
        states.forEach { state ->
            ListenScope.entries.forEach { scope ->
                val expected = state.alreadyRunning && scope == ListenScope.ForegroundOnly && !state.appVisible
                assertEquals("$state scope=$scope", expected, ListeningLauncher.shouldStop(state.alreadyRunning, state.appVisible, scope))
            }
        }
    }

    @Test
    fun mayRunIsAlwaysOrOnScreen() {
        states.forEach { state ->
            ListenScope.entries.forEach { scope ->
                assertEquals("$state scope=$scope", scope == ListenScope.Always || state.appVisible, ListeningLauncher.mayRun(scope, state.appVisible))
            }
        }
    }

    @Test
    fun theStandForcesTheForegroundScopeAndTheWakeWordOn() {
        ListenScope.entries.forEach { scope ->
            assertEquals("$scope", ListenScope.ForegroundOnly, effectiveScope(scope, standOn = true))
            assertEquals("$scope", scope, effectiveScope(scope, standOn = false))
        }
        flags.forEach { settingOn ->
            assertTrue("stand on wakes the word whatever the setting", effectiveWakeOn(settingOn, standOn = true))
            assertEquals("$settingOn", settingOn, effectiveWakeOn(settingOn, standOn = false))
        }
    }

    private fun start(state: State, scope: ListenScope) =
        ListeningLauncher.shouldStart(state.paired, state.wakeEnabled, state.micGranted, state.alreadyRunning, state.appVisible, scope)

    @Test
    fun syncStartsOnceAndNeverTwice() {
        val voice = FakeVoiceControl()
        val controller = ListeningController(voice)
        controller.sync(paired = true, wakeEnabled = true, micGranted = true, appVisible = true, scope = ListenScope.Always)
        controller.sync(paired = true, wakeEnabled = true, micGranted = true, appVisible = true, scope = ListenScope.Always)
        assertEquals(1, voice.starts)
    }

    @Test
    fun syncWithDeniedPermissionDoesNotStartAgain() {
        val voice = FakeVoiceControl()
        val controller = ListeningController(voice)
        repeat(5) { controller.sync(paired = true, wakeEnabled = true, micGranted = false, appVisible = true, scope = ListenScope.Always) }
        assertEquals(0, voice.starts)
    }

    @Test
    fun syncStartsWhenTheScopeIsForegroundOnlyAndTheAppIsOnScreen() {
        val voice = FakeVoiceControl()
        ListeningController(voice).sync(paired = true, wakeEnabled = true, micGranted = true, appVisible = true, scope = ListenScope.ForegroundOnly)
        assertEquals(1, voice.starts)
    }

    @Test
    fun syncNeverStartsWhenTheScopeIsForegroundOnlyAndTheAppIsNot() {
        val voice = FakeVoiceControl()
        val controller = ListeningController(voice)
        repeat(5) { controller.sync(paired = true, wakeEnabled = true, micGranted = true, appVisible = false, scope = ListenScope.ForegroundOnly) }
        assertEquals(0, voice.starts)
    }

    @Test
    fun aSleepingServiceIsWokenByAnAppOpen() {
        val voice = FakeVoiceControl(running = true)
        ListeningController(voice).open(sleeping = true)
        assertEquals(1, voice.wakes)
        assertEquals("the open neither starts a second service", 0, voice.starts)
        assertEquals("nor keeps the wake word of a service that listens", 0, voice.keeps)
    }

    @Test
    fun anAwakeRunningServiceIsLeftAlone() {
        val voice = FakeVoiceControl(running = true)
        ListeningController(voice).open(sleeping = false)
        assertEquals(0, voice.starts)
        assertEquals(0, voice.wakes)
    }

    @Test
    fun aSleepingServiceWithTheWakeWordOffIsNotWoken() {
        val voice = FakeVoiceControl(running = true)
        ListeningController(voice).open(wakeEnabled = false, sleeping = true)
        assertEquals(0, voice.wakes)
        assertEquals(0, voice.starts)
    }

    /** The app opening with the service on screen: the sync the Activity's resume runs. */
    private fun ListeningController.open(
        paired: Boolean = true,
        wakeEnabled: Boolean = true,
        micGranted: Boolean = true,
        sleeping: Boolean = false,
    ) = sync(paired = paired, wakeEnabled = wakeEnabled, micGranted = micGranted, appVisible = true, scope = ListenScope.Always, sleeping = sleeping)

    @Test
    fun hiddenStopsTheWakeWordOnlyWhenTheScopeSaysSo() {
        val foregroundOnly = FakeVoiceControl(running = true)
        ListeningController(foregroundOnly).hidden(appVisible = false, scope = ListenScope.ForegroundOnly)
        assertEquals(1, foregroundOnly.stops)

        val always = FakeVoiceControl(running = true)
        ListeningController(always).hidden(appVisible = false, scope = ListenScope.Always)
        assertEquals(0, always.stops)

        val onScreen = FakeVoiceControl(running = true)
        ListeningController(onScreen).hidden(appVisible = true, scope = ListenScope.ForegroundOnly)
        assertEquals(0, onScreen.stops)
    }

    @Test
    fun hiddenWithNothingRunningDoesNothing() {
        val voice = FakeVoiceControl(running = false)
        ListeningController(voice).hidden(appVisible = false, scope = ListenScope.ForegroundOnly)
        assertEquals(0, voice.stops)
    }

    @Test
    fun syncWithARunningServiceAndTheAppOnScreenKeepsTheWakeWord() {
        val voice = FakeVoiceControl(running = true)
        ListeningController(voice).sync(paired = true, wakeEnabled = true, micGranted = true, appVisible = true, scope = ListenScope.ForegroundOnly)
        assertEquals(0, voice.starts)
        assertEquals(1, voice.keeps)
    }

    @Test
    fun syncWithTheAppAwayLeavesARunningServiceAlone() {
        val voice = FakeVoiceControl(running = true)
        ListeningController(voice).sync(paired = true, wakeEnabled = true, micGranted = true, appVisible = false, scope = ListenScope.ForegroundOnly)
        assertEquals(0, voice.starts)
        assertEquals(0, voice.keeps)
    }

    @Test
    fun syncWithNothingRunningStartsAndNeverKeeps() {
        val voice = FakeVoiceControl()
        ListeningController(voice).sync(paired = true, wakeEnabled = true, micGranted = true, appVisible = true, scope = ListenScope.Always)
        assertEquals(1, voice.starts)
        assertEquals(0, voice.keeps)
    }

    @Test
    fun aReturnDuringACaptureCancelsTheStopTheHideArmed() {
        val voice = FakeVoiceControl(running = true)
        voice.capturing = true
        val controller = ListeningController(voice)
        controller.hidden(appVisible = false, scope = ListenScope.ForegroundOnly)
        assertTrue("the hide arms the stop for the capture's end", voice.stopWhenIdle)
        controller.sync(paired = true, wakeEnabled = true, micGranted = true, appVisible = true, scope = ListenScope.ForegroundOnly)
        assertEquals("the return neither starts a second service nor stops the wake word", 0, voice.starts)
        assertEquals(1, voice.keeps)
        assertFalse("the return cancels the armed stop", voice.stopWhenIdle)
        assertEquals(
            "the service stays up when the capture ends",
            IdleAction.Stay,
            idleAction(
                captureRunning = false,
                wakeEnabled = true,
                stopWhenIdle = voice.stopWhenIdle,
                reopenWhenIdle = false,
                silenced = false,
                otherPauses = emptySet(),
            ),
        )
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