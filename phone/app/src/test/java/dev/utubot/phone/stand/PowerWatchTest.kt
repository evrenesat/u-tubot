package dev.utubot.phone.stand

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class PowerWatchTest {
    private class FakePowerSource : PowerSource {
        val events = mutableListOf<StandEvent>()
        var registered = 0
        var unregistered = 0
        var first = PowerReading(charging = false, percent = null)
        private var onReading: ((PowerReading) -> Unit)? = null

        override fun read() = first

        override fun register(onReading: (PowerReading) -> Unit) {
            registered++
            this.onReading = onReading
        }

        override fun unregister() {
            unregistered++
            onReading = null
        }

        fun push(reading: PowerReading) {
            onReading?.invoke(reading)
        }

        fun watch() = PowerWatch(this) { events.add(it) }
    }

    private val source = FakePowerSource()

    @Test
    fun startReadsOnceThenRegisters() {
        val watch = source.watch()
        assertEquals(0, source.registered)
        assertEquals(0, source.unregistered)
        watch.start()
        assertEquals(1, source.registered)
        assertEquals(listOf<StandEvent>(StandEvent.ChargerOff), source.events)
        assertEquals(0, source.unregistered)
    }

    @Test
    fun startTwiceRegistersOnce() {
        val watch = source.watch()
        watch.start()
        watch.start()
        assertEquals(1, source.registered)
        assertEquals(0, source.unregistered)
    }

    @Test
    fun stopUnregistersAndLeavesTheSourceAlone() {
        val watch = source.watch()
        watch.start()
        watch.stop()
        assertEquals(1, source.registered)
        assertEquals(1, source.unregistered)
        val seen = source.events.size
        source.push(PowerReading(charging = true, percent = 50))
        assertEquals(seen, source.events.size)
    }

    @Test
    fun theChargerChangesArriveInOrderAndOnlyWhenTheyChange() {
        source.first = PowerReading(charging = false, percent = 80)
        val watch = source.watch()
        watch.start()
        source.push(PowerReading(charging = false, percent = 70))
        source.push(PowerReading(charging = true, percent = 70))
        source.push(PowerReading(charging = true, percent = 71))
        source.push(PowerReading(charging = false, percent = 71))
        watch.stop()
        assertEquals(
            listOf(StandEvent.ChargerOff, StandEvent.ChargerOn, StandEvent.ChargerOff),
            source.events,
        )
    }

    @Test
    fun aChargingStartReportsChargerOn() {
        source.first = PowerReading(charging = true, percent = 100)
        source.watch().start()
        assertEquals(listOf<StandEvent>(StandEvent.ChargerOn), source.events)
    }

    @Test
    fun batteryLowComesOncePerCrossingAndNeverTwiceForOneStep() {
        source.first = PowerReading(charging = false, percent = 80)
        val watch = source.watch()
        watch.start()
        source.push(PowerReading(charging = false, percent = 40))
        source.push(PowerReading(charging = false, percent = STAND_BATTERY_LOW_PERCENT))
        source.push(PowerReading(charging = false, percent = STAND_BATTERY_LOW_PERCENT))
        source.push(PowerReading(charging = false, percent = 5))
        source.push(PowerReading(charging = false, percent = 21))
        source.push(PowerReading(charging = false, percent = STAND_BATTERY_LOW_PERCENT))
        watch.stop()
        assertEquals(2, source.events.count { it == StandEvent.BatteryLow })
    }

    @Test
    fun batteryLowNeverComesWhileCharging() {
        source.first = PowerReading(charging = true, percent = 80)
        val watch = source.watch()
        watch.start()
        source.push(PowerReading(charging = true, percent = 5))
        source.push(PowerReading(charging = false, percent = 5))
        watch.stop()
        assertTrue(source.events.none { it == StandEvent.BatteryLow })
    }

    @Test
    fun aReadingWithoutAPercentNeverStepsTheBatteryLow() {
        source.first = PowerReading(charging = false, percent = null)
        val watch = source.watch()
        watch.start()
        source.push(PowerReading(charging = false, percent = null))
        source.push(PowerReading(charging = false, percent = 5))
        watch.stop()
        assertTrue(source.events.none { it == StandEvent.BatteryLow })
    }

    @Test
    fun pluggedIsChargingOnlyWhenSomethingIsPluggedIn() {
        assertFalse(isCharging(0))
        assertTrue(isCharging(1))
        assertTrue(isCharging(-1))
    }

    @Test
    fun thePercentIsWholeAndUnknownWithoutAScale() {
        assertEquals(50, batteryPercent(50, 100))
        assertEquals(0, batteryPercent(0, 100))
        assertNull(batteryPercent(50, 0))
        assertNull(batteryPercent(50, -1))
    }
}