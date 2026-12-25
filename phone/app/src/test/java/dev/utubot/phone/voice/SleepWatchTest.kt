package dev.utubot.phone.voice

import org.junit.Assert.assertEquals
import org.junit.Test

class SleepWatchTest {
    private val minute = 60_000L

    private class Harness(afterMin: Int = DEFAULT_SLEEP_AFTER_MIN, awakeWhileCharging: Boolean = false) {
        var now = 0L
        var busy = false
        var resumed = false
        var charging = false
        val phases = mutableListOf<SleepPhase>()

        val watch = SleepWatch(
            settings = { VoiceSettings(sleepAfterMin = afterMin, sleepAwakeWhileCharging = awakeWhileCharging) },
            clock = { now },
            busy = { busy },
            appResumed = { resumed },
            charging = { charging },
            onPhase = { phases += it },
        )

        fun tickAfter(ms: Long) {
            now += ms
            watch.tick()
        }
    }

    @Test
    fun nothingIsReportedBeforeTheLastMinute() {
        val h = Harness()
        h.tickAfter(28 * minute)
        h.tickAfter(0)
        assertEquals(emptyList<SleepPhase>(), h.phases)
    }

    @Test
    fun warningOnceAt29MinutesAndSleepingOnceAt30() {
        val h = Harness()
        h.tickAfter(29 * minute)
        h.tickAfter(0)
        assertEquals(listOf(SleepPhase.Warning), h.phases)
        h.tickAfter(minute)
        h.tickAfter(10 * minute)
        assertEquals(listOf(SleepPhase.Warning, SleepPhase.Sleeping), h.phases)
    }

    @Test
    fun aBusyServiceStaysActiveAndItsIdleTimeStartsAgain() {
        val h = Harness()
        h.busy = true
        h.tickAfter(40 * minute)
        assertEquals(emptyList<SleepPhase>(), h.phases)
        h.busy = false
        h.tickAfter(0)
        assertEquals(emptyList<SleepPhase>(), h.phases)
        h.tickAfter(29 * minute)
        assertEquals(listOf(SleepPhase.Warning), h.phases)
        h.tickAfter(minute)
        assertEquals(listOf(SleepPhase.Warning, SleepPhase.Sleeping), h.phases)
    }

    @Test
    fun anAppOnScreenHoldsActiveAndCountsAsUse() {
        val h = Harness()
        h.resumed = true
        h.tickAfter(120 * minute)
        assertEquals(emptyList<SleepPhase>(), h.phases)
        h.resumed = false
        h.tickAfter(29 * minute)
        assertEquals(listOf(SleepPhase.Warning), h.phases)
    }

    @Test
    fun aClockJumpOfThreeHoursSleepsInOneTick() {
        val h = Harness()
        h.tickAfter(180 * minute)
        assertEquals(listOf(SleepPhase.Sleeping), h.phases)
    }

    @Test
    fun chargingHoldsActiveOnlyWithTheSetting() {
        val held = Harness(awakeWhileCharging = true)
        held.charging = true
        held.tickAfter(180 * minute)
        assertEquals(emptyList<SleepPhase>(), held.phases)
        val plain = Harness()
        plain.charging = true
        plain.tickAfter(180 * minute)
        assertEquals(listOf(SleepPhase.Sleeping), plain.phases)
    }

    @Test
    fun neverNeverReportsAPhase() {
        val h = Harness(afterMin = SLEEP_NEVER)
        h.tickAfter(600 * minute)
        assertEquals(emptyList<SleepPhase>(), h.phases)
    }
}
