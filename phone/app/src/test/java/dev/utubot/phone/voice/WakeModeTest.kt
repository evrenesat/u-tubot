package dev.utubot.phone.voice

import org.junit.Assert.assertEquals
import org.junit.Test

class WakeModeTest {
    @Test
    fun offWinsOverAPause() {
        assertEquals(WakeMode.Off, wakeModeOf(wakeEnabled = false, pausedUntilMs = 2_000L, nowMs = 1_000L))
    }

    @Test
    fun aFutureTimeIsPausedUntil() {
        assertEquals(WakeMode.PausedUntil(2_000L), wakeModeOf(wakeEnabled = true, pausedUntilMs = 2_000L, nowMs = 1_000L))
    }

    @Test
    fun aPastTimeAndZeroAreOn() {
        assertEquals(WakeMode.On, wakeModeOf(wakeEnabled = true, pausedUntilMs = 900L, nowMs = 1_000L))
        assertEquals(WakeMode.On, wakeModeOf(wakeEnabled = true, pausedUntilMs = 1_000L, nowMs = 1_000L))
        assertEquals(WakeMode.On, wakeModeOf(wakeEnabled = true, pausedUntilMs = 0L, nowMs = 1_000L))
    }

    @Test
    fun remainingPauseMsNeverGoesBelowZero() {
        assertEquals(1_000L, remainingPauseMs(2_000L, 1_000L))
        assertEquals(0L, remainingPauseMs(1_000L, 1_000L))
        assertEquals(0L, remainingPauseMs(900L, 1_000L))
    }
}
