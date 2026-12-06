package dev.utubot.phone.voice

import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.test.UnconfinedTestDispatcher
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

@OptIn(ExperimentalCoroutinesApi::class)
class ServiceIdleTest {
    private class Harness(
        val idle: ServiceIdle,
        val pauses: MutableStateFlow<Set<String>>,
        val actions: MutableList<String>,
    )

    private fun harness(scope: kotlinx.coroutines.CoroutineScope, held: Set<String>, capturing: () -> Boolean = { false }): Harness {
        val pauses = MutableStateFlow(held)
        val actions = mutableListOf<String>()
        val idle = ServiceIdle(
            scope = scope,
            pauses = pauses,
            inputs = { IdleInputs(capturing(), wakeEnabled = false, stopWhenIdle = false, reopenWhenIdle = false, silenced = false) },
            act = { if (it != IdleAction.Stay) actions += it.name },
        )
        return Harness(idle, pauses, actions)
    }

    @Test
    fun aPauseHeldBeforeTheCollectorSubscribesShutsADeliveredTapDownWhenItEnds() = runTest {
        val h = harness(this, held = setOf(PAUSE_REASON_OTHER_APP))
        h.idle.tapStarted()
        h.idle.attach { block -> backgroundScope.launch(UnconfinedTestDispatcher(testScheduler)) { block() } }
        assertEquals("a pending tap holds the service up", emptyList<String>(), h.actions)
        h.idle.tapDelivered()
        assertEquals("a delivered tap does not settle while the pause is held", emptyList<String>(), h.actions)
        h.pauses.value = emptySet()
        assertEquals(listOf(IdleAction.Shutdown.name), h.actions)
    }

    @Test
    fun aPauseHeldWhileThePagePlaysStopsThePageOnceAndShutsDownAfterTheRefusal() = runTest {
        val events = mutableListOf<String>()
        var pageStops = 0
        val h = harness(this, held = setOf(PAUSE_REASON_PAGE))
        val loop = VoiceLoop(
            this, FakeApi(), null, FakeSpeaker(), FakeCue(), { 15 }, null, { error("unexpected $it") },
            { events += "message" },
            onStopPlayback = { pageStops++ },
            isPaused = { true }, pausedText = { "paused" }, onRefused = { h.idle.tapRefused() },
        )
        loop.playbackStarted()
        h.idle.tapStarted()
        h.idle.attach { block -> backgroundScope.launch(UnconfinedTestDispatcher(testScheduler)) { block() } }
        loop.tap()
        h.idle.tapDelivered()
        loop.pause()
        loop.playbackEnded()
        advanceUntilIdle()
        assertEquals(1, pageStops)
        assertEquals(listOf("message"), events)
        assertEquals(listOf(IdleAction.Shutdown.name), h.actions)
        loop.stop()
    }

    @Test
    fun aPauseHeldBeforeTheCollectorSubscribesRefusesThePendingTapThenShutsDown() = runTest {
        val events = mutableListOf<String>()
        val h = harness(this, held = setOf(PAUSE_REASON_OTHER_APP))
        val loop = VoiceLoop(
            this, FakeApi(), null, FakeSpeaker(), FakeCue(), { 15 }, null, { error("unexpected $it") },
            { events += "message" },
            isPaused = { true }, pausedText = { "paused" }, onRefused = { h.idle.tapRefused() },
        )
        h.idle.tapStarted()
        h.idle.attach { block -> backgroundScope.launch(UnconfinedTestDispatcher(testScheduler)) { block() } }
        loop.start()
        loop.tap()
        h.idle.tapDelivered()
        advanceUntilIdle()
        assertEquals(listOf("message"), events)
        assertEquals(listOf(IdleAction.Shutdown.name), h.actions)
        loop.stop()
    }

    @Test
    fun aCallPauseArrivingBeforeTheTapStillLetsTheTapShowItsMessage() = runTest {
        val events = mutableListOf<String>()
        val h = harness(this, held = emptySet())
        val loop = VoiceLoop(
            this, FakeApi(), null, FakeSpeaker(), FakeCue(), { 15 }, null, { error("unexpected $it") },
            { events += "message" },
            isPaused = { true }, pausedText = { "paused" }, onRefused = { h.idle.tapRefused() },
        )
        h.idle.attach { block -> backgroundScope.launch(UnconfinedTestDispatcher(testScheduler)) { block() } }
        loop.start()
        h.idle.tapStarted()
        h.pauses.value = setOf(PAUSE_REASON_OTHER_APP)
        assertEquals("the pause does not shut down a pending tap", emptyList<String>(), h.actions)
        loop.tap()
        h.idle.tapDelivered()
        advanceUntilIdle()
        assertEquals(listOf("message"), events)
        assertEquals(listOf(IdleAction.Shutdown.name), h.actions)
        loop.stop()
    }

    @Test
    fun aTapThatStartsARecordingIsNotSettledAfterwards() = runTest {
        val h = harness(this, held = emptySet(), capturing = { true })
        val loop = VoiceLoop(this, FakeApi(), null, FakeSpeaker(), FakeCue(), { 15 }, null, { error("unexpected $it") }, { })
        h.idle.attach { block -> backgroundScope.launch(UnconfinedTestDispatcher(testScheduler)) { block() } }
        loop.start()
        h.idle.tapStarted()
        loop.tap()
        h.idle.tapDelivered()
        advanceUntilIdle()
        assertEquals("an accepted tap is never cut off by the idle rule", VoiceState.Recording, loop.state.value.state)
        assertTrue(h.actions.isEmpty())
        loop.stop()
    }

    @Test
    fun aPauseHeldWhenTheCollectorStartsSettlesTheService() = runTest {
        val h = harness(this, held = setOf(PAUSE_REASON_USER))
        h.idle.attach { block -> backgroundScope.launch(UnconfinedTestDispatcher(testScheduler)) { block() } }
        assertEquals(listOf(IdleAction.Shutdown.name), h.actions)
    }

    @Test
    fun aPauseThatStartsLaterSettlesTheService() = runTest {
        val h = harness(this, held = emptySet())
        h.idle.attach { block -> backgroundScope.launch(UnconfinedTestDispatcher(testScheduler)) { block() } }
        assertTrue(h.actions.isEmpty())
        h.pauses.value = setOf(PAUSE_REASON_PAGE)
        assertEquals(listOf(IdleAction.Shutdown.name), h.actions)
    }
}
