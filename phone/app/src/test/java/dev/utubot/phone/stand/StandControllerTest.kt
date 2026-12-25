package dev.utubot.phone.stand

import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.toList
import kotlinx.coroutines.launch
import kotlinx.coroutines.test.advanceTimeBy
import kotlinx.coroutines.test.runCurrent
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

private const val TOUCH_GAP_MS = 10_000L
private const val TOUCHES_BEFORE_IDLE = 5

@OptIn(ExperimentalCoroutinesApi::class)
class StandControllerTest {
    private val lines = mutableListOf<String>()

    private fun controller(scope: CoroutineScope) = StandController(scope, log = { lines += it })

    /** The phone on its charger, on screen, with the owner's switch on: only the idle is missing. */
    private fun ready(scope: CoroutineScope) = controller(scope).apply {
        send(StandEvent.AppVisible)
        send(StandEvent.ChargerOn)
        send(StandEvent.AutoSetting(true))
    }

    @Test
    fun idleOnTheChargerWithTheSwitchOnTurnsTheStandOn() = runTest {
        val control = ready(this)
        advanceTimeBy(STAND_IDLE_MS - 1)
        runCurrent()
        assertFalse(control.state.value.on)
        advanceTimeBy(1)
        runCurrent()
        assertTrue(control.state.value.on)
        assertEquals(StandEntry.Charger, control.state.value.entry)
        assertEquals(listOf("stand: IdleReached -> on (Charger)"), lines)
    }

    @Test
    fun aTouchEveryTenSecondsKeepsTheStandOff() = runTest {
        val control = ready(this)
        repeat(TOUCHES_BEFORE_IDLE) {
            advanceTimeBy(TOUCH_GAP_MS)
            runCurrent()
            control.send(StandEvent.Touch)
        }
        advanceTimeBy(TOUCH_GAP_MS)
        runCurrent()
        assertFalse(control.state.value.on)
        assertTrue(lines.isEmpty())
    }

    @Test
    fun aTouchLeavesTheStandAndTheChargerBringsItBackAfterTheIdle() = runTest {
        val control = ready(this)
        advanceTimeBy(STAND_IDLE_MS)
        runCurrent()
        assertTrue(control.state.value.on)
        control.send(StandEvent.Touch)
        assertFalse(control.state.value.on)
        advanceTimeBy(STAND_IDLE_MS)
        runCurrent()
        assertTrue(control.state.value.on)
        assertEquals(StandEntry.Charger, control.state.value.entry)
        assertEquals(
            listOf("stand: IdleReached -> on (Charger)", "stand: Touch -> off (Charger)", "stand: IdleReached -> on (Charger)"),
            lines,
        )
    }

    @Test
    fun hidingTheAppCancelsTheIdleTimer() = runTest {
        val control = ready(this)
        control.send(StandEvent.AppHidden)
        val hidden = control.state.value
        advanceTimeBy(STAND_IDLE_MS * 2)
        runCurrent()
        assertEquals(hidden, control.state.value)
        assertFalse(control.state.value.on)
        assertTrue(lines.isEmpty())
    }

    @Test
    fun theStateFlowShowsEachChangeOnce() = runTest {
        val control = controller(this)
        val seen = mutableListOf<StandState>()
        backgroundScope.launch { control.state.toList(seen) }
        runCurrent()
        listOf(StandEvent.AppVisible, StandEvent.AppVisible, StandEvent.ChargerOn, StandEvent.Touch).forEach { event ->
            control.send(event)
            runCurrent()
        }
        assertEquals(
            listOf(
                StandState(),
                StandState(visible = true),
                StandState(visible = true, charging = true),
            ),
            seen,
        )
    }
}