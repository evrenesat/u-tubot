package dev.utubot.phone.voice

import org.junit.Assert.assertEquals
import org.junit.Test

class SleepPolicyTest {
    private val min = 60_000L

    @Test
    fun activeAt28MinWarningAt29SleepingAt30() {
        assertEquals(SleepPhase.Active, sleepPhase(0, 28 * min, 30, false, false, false, false))
        assertEquals(SleepPhase.Warning, sleepPhase(0, 29 * min, 30, false, false, false, false))
        assertEquals(SleepPhase.Sleeping, sleepPhase(0, 30 * min, 30, false, false, false, false))
    }

    @Test
    fun threeHoursOfIdleIsSleepingNotWarning() {
        assertEquals(SleepPhase.Sleeping, sleepPhase(0, 180 * min, 30, false, false, false, false))
    }

    @Test
    fun anyLaterUseGivesActiveAgain() {
        val now = 200 * min
        assertEquals(SleepPhase.Active, sleepPhase(now - 5 * min, now, 30, false, false, false, false))
        assertEquals(SleepPhase.Warning, sleepPhase(now - 29 * min, now, 30, false, false, false, false))
    }

    @Test
    fun neverIsAlwaysActive() {
        assertEquals(SleepPhase.Active, sleepPhase(0, 600 * min, SLEEP_NEVER, false, false, false, false))
    }

    @Test
    fun busyHoldsActive() {
        assertEquals(SleepPhase.Active, sleepPhase(0, 180 * min, 30, true, false, false, false))
    }

    @Test
    fun resumedAppHoldsActive() {
        assertEquals(SleepPhase.Active, sleepPhase(0, 180 * min, 30, false, true, false, false))
    }

    @Test
    fun chargingHoldsActiveOnlyWithTheSetting() {
        assertEquals(SleepPhase.Sleeping, sleepPhase(0, 180 * min, 30, false, false, true, false))
        assertEquals(SleepPhase.Active, sleepPhase(0, 180 * min, 30, false, false, true, true))
    }

    @Test
    fun aClockThatWentBackwardsIsActive() {
        assertEquals(SleepPhase.Active, sleepPhase(10 * min, 5 * min, 30, false, false, false, false))
    }

    @Test
    fun sleepChoiceLabelsAreShort() {
        assertEquals("Never", sleepChoiceLabel(0))
        assertEquals("5 min", sleepChoiceLabel(5))
        assertEquals("15 min", sleepChoiceLabel(15))
        assertEquals("30 min", sleepChoiceLabel(30))
        assertEquals("1 hour", sleepChoiceLabel(60))
        assertEquals("2 hours", sleepChoiceLabel(120))
    }

    @Test
    fun clampKeepsChoicesAndNeverAndDefaultsTheRest() {
        assertEquals(DEFAULT_SLEEP_AFTER_MIN, clampSleepAfter(7))
        assertEquals(SLEEP_NEVER, clampSleepAfter(0))
        assertEquals(120, clampSleepAfter(120))
        assertEquals(DEFAULT_SLEEP_AFTER_MIN, clampSleepAfter(-5))
    }
}