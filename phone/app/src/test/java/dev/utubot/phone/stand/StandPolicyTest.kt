package dev.utubot.phone.stand

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class StandPolicyTest {
    private val off = StandState(visible = true)
    private val onButton = StandState(on = true, entry = StandEntry.Button, visible = true)
    private val onCharger = StandState(on = true, entry = StandEntry.Charger, visible = true, charging = true, idle = true)
    private val onAutoCharger = StandState(on = true, entry = StandEntry.Charger, visible = true, charging = true, idle = true, auto = true)

    @Test
    fun everyEventHasOneNextStateFromEachOfTheFourStates() {
        table().forEach { row ->
            val event = row.event
            assertEquals("$event from off", row.off, standNext(off, event))
            assertEquals("$event from a Button stand", row.button, standNext(onButton, event))
            assertEquals("$event from a Charger stand", row.charger, standNext(onCharger, event))
            assertEquals("$event from an auto Charger stand", row.auto, standNext(onAutoCharger, event))
        }
    }

    @Test
    fun theConstantsAreTheOnesTheOwnerSet() {
        assertEquals(30_000L, STAND_IDLE_MS)
        assertEquals(20, STAND_BATTERY_LOW_PERCENT)
    }

    @Test
    fun theChargerWhileTheOwnerTypesDoesNotEnter() {
        val typing = StandState(auto = true, charging = true, visible = true)
        assertEquals(StandState(auto = true, charging = true, visible = true, idle = false), standNext(typing, StandEvent.Touch))
        assertEquals(
            StandState(auto = true, charging = true, visible = true, idle = false),
            standNext(typing, StandEvent.ChargerOn),
        )
    }

    @Test
    fun unpluggingLeavesAChargerStandButNotAButtonOne() {
        val unplugged = standNext(onCharger, StandEvent.ChargerOff)
        assertFalse(unplugged.on)
        assertNull(unplugged.entry)
        assertFalse(unplugged.charging)
        assertEquals(onButton, standNext(onButton.copy(charging = true), StandEvent.ChargerOff))
    }

    @Test
    fun hidingTheAppLeavesTheStandWhateverTheEntry() {
        listOf(onButton, onCharger).forEach { standing ->
            val hidden = standNext(standing, StandEvent.AppHidden)
            assertFalse(hidden.on)
            assertFalse(hidden.visible)
        }
    }

    @Test
    fun aTouchLeavesAndTheChargerBringsTheStandBackOnTheNextIdle() {
        val ready = StandState(auto = true, charging = true, visible = true, idle = true)
        val pressed = standNext(ready, StandEvent.Button)
        assertEquals(StandEntry.Button, pressed.entry)
        val touched = standNext(pressed, StandEvent.Touch)
        assertFalse(touched.on)
        val idle = standNext(touched, StandEvent.IdleReached)
        assertTrue(idle.on)
        assertEquals(StandEntry.Charger, idle.entry)
    }

    @Test
    fun theOwnerLeavesAnAutoStandAndItStaysOutUntilTheNextIdle() {
        listOf(StandEvent.Button, StandEvent.Back).forEach { event ->
            val left = standNext(onAutoCharger, event)
            assertFalse("$event must leave the auto stand", left.on)
            assertNull("$event must clear the entry", left.entry)
            assertFalse("$event must reset idle so the stand does not re-enter", left.idle)
        }
        val idle = standNext(standNext(onAutoCharger, StandEvent.Back), StandEvent.IdleReached)
        assertTrue(idle.on)
        assertEquals(StandEntry.Charger, idle.entry)
    }

    @Test
    fun theAutoStandEntersOnlyWhenEveryGuardHolds() {
        val ready = StandState(auto = true, charging = true, visible = true, idle = true)
        assertEquals(StandEntry.Charger, standNext(ready, StandEvent.AutoSetting(true)).entry)
        assertNull(standNext(ready.copy(auto = false), StandEvent.AutoSetting(false)).entry)
        assertNull(standNext(ready.copy(charging = false), StandEvent.AutoSetting(true)).entry)
        assertNull(standNext(ready.copy(visible = false), StandEvent.AutoSetting(true)).entry)
        assertNull(standNext(ready.copy(idle = false), StandEvent.AutoSetting(true)).entry)
        assertNull(standNext(ready.copy(blocked = true), StandEvent.AutoSetting(true)).entry)
        val standing = ready.copy(on = true, entry = StandEntry.Button)
        assertEquals(StandEntry.Button, standNext(standing, StandEvent.AutoSetting(true)).entry)
    }

    @Test
    fun aLowBatteryLeavesOnlyWhenThePhoneIsNotOnTheCharger() {
        assertEquals(onCharger, standNext(onCharger, StandEvent.BatteryLow))
        assertEquals(off, standNext(onButton, StandEvent.BatteryLow))
    }

    @Test
    fun aLowBatteryNeverHoldsTheAutomaticEntryOff() {
        val entered = standNext(StandState(auto = true, charging = true, visible = true, idle = true), StandEvent.BatteryLow)
        assertTrue(entered.on)
        assertEquals(StandEntry.Charger, entered.entry)
    }

    @Test
    fun theButtonDoesNotEnterWhileBlockedOrWhileHidden() {
        assertEquals(
            StandState(visible = true, blocked = true),
            standNext(StandState(visible = true, blocked = true), StandEvent.Button),
        )
        assertEquals(
            StandState(visible = false),
            standNext(StandState(visible = false), StandEvent.Button),
        )
    }

    private class Row(val event: StandEvent, val off: StandState, val button: StandState, val charger: StandState, val auto: StandState)

    private fun table(): List<Row> = listOf(
        Row(
            StandEvent.Button,
            StandState(on = true, entry = StandEntry.Button, visible = true),
            off,
            StandState(visible = true, charging = true),
            StandState(visible = true, charging = true, auto = true),
        ),
        Row(
            StandEvent.ChargerOn,
            StandState(visible = true, charging = true),
            StandState(on = true, entry = StandEntry.Button, visible = true, charging = true),
            StandState(on = true, entry = StandEntry.Charger, visible = true, charging = true),
            StandState(on = true, entry = StandEntry.Charger, visible = true, charging = true, auto = true),
        ),
        Row(StandEvent.ChargerOff, off, onButton, StandState(visible = true, charging = false, idle = true), StandState(visible = true, idle = true, auto = true)),
        Row(
            StandEvent.AppVisible,
            off,
            onButton,
            StandState(on = true, entry = StandEntry.Charger, visible = true, charging = true),
            StandState(on = true, entry = StandEntry.Charger, visible = true, charging = true, auto = true),
        ),
        Row(
            StandEvent.AppHidden,
            StandState(visible = false),
            StandState(visible = false),
            StandState(visible = false, charging = true),
            StandState(visible = false, charging = true, auto = true),
        ),
        Row(StandEvent.Touch, off, off, StandState(visible = true, charging = true), StandState(visible = true, charging = true, auto = true)),
        Row(
            StandEvent.IdleReached,
            StandState(visible = true, idle = true),
            StandState(on = true, entry = StandEntry.Button, visible = true, idle = true),
            onCharger,
            onAutoCharger,
        ),
        Row(
            StandEvent.Back,
            off,
            off,
            StandState(visible = true, charging = true),
            StandState(visible = true, charging = true, auto = true),
        ),
        Row(StandEvent.BatteryLow, off, off, onCharger, onAutoCharger),
        Row(
            StandEvent.Blocked(true),
            StandState(visible = true, blocked = true),
            StandState(visible = true, blocked = true),
            StandState(visible = true, charging = true, idle = true, blocked = true),
            StandState(visible = true, charging = true, idle = true, blocked = true, auto = true),
        ),
        Row(StandEvent.Blocked(false), off, onButton, onCharger, onAutoCharger),
        Row(
            StandEvent.AutoSetting(true),
            StandState(visible = true, auto = true),
            StandState(on = true, entry = StandEntry.Button, visible = true, auto = true),
            StandState(on = true, entry = StandEntry.Charger, visible = true, charging = true, idle = true, auto = true),
            onAutoCharger,
        ),
        Row(StandEvent.AutoSetting(false), off, onButton, onCharger, onCharger),
    )
}