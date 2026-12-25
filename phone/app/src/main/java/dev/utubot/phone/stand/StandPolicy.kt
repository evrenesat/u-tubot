package dev.utubot.phone.stand

/** How long the phone must sit still before the stand starts on its own, and the battery a low stand steps out on. */
const val STAND_IDLE_MS = 30_000L
const val STAND_BATTERY_LOW_PERCENT = 20

/** What put the phone in the stand: the owner's button, or the charger while the phone is idle. */
enum class StandEntry { Button, Charger }

/** Everything the stand rule reads and writes. */
data class StandState(
    val on: Boolean = false,
    val entry: StandEntry? = null,
    val visible: Boolean = false,
    val charging: Boolean = false,
    val idle: Boolean = false,
    val blocked: Boolean = false,
    val auto: Boolean = false,
)

sealed interface StandEvent {
    data object Button : StandEvent
    data object ChargerOn : StandEvent
    data object ChargerOff : StandEvent
    data object AppVisible : StandEvent
    data object AppHidden : StandEvent
    data object Touch : StandEvent
    data object IdleReached : StandEvent
    data object Back : StandEvent
    data object BatteryLow : StandEvent
    data class Blocked(val on: Boolean) : StandEvent
    data class AutoSetting(val on: Boolean) : StandEvent
}

/**
 * The whole stand rule: one event applied to one state gives the next state. An event first does its own thing (a press
 * in, a press out, a touch wakes nothing and leaves a stand, the app going away leaves one whatever the entry was), then
 * one automatic rule runs: out of the stand, with the switch on, on the charger, with the screen on, idle and unblocked,
 * the stand comes back on its own. The Button and Back press out and reset idle, so the automatic rule waits for the next
 * idle instead of bringing the stand straight back; a low battery steps an on-stand out off the charger and is never an
 * entry gate, the percent being what the glue reports [STAND_BATTERY_LOW_PERCENT] against.
 */
fun standNext(state: StandState, event: StandEvent): StandState = standMayEnter(ownRule(state, event))

private fun ownRule(state: StandState, event: StandEvent): StandState = when (event) {
    StandEvent.Button -> when {
        state.on -> state.ownerLeave()
        state.visible && !state.blocked -> state.enterWith(StandEntry.Button)
        else -> state
    }
    StandEvent.Touch -> state.touch()
    StandEvent.Back -> if (state.on) state.ownerLeave() else state
    StandEvent.AppVisible -> state.copy(visible = true, idle = false)
    StandEvent.AppHidden -> state.hide()
    StandEvent.ChargerOn -> state.copy(charging = true, idle = false)
    StandEvent.ChargerOff -> state.unplug()
    StandEvent.BatteryLow -> if (state.on && !state.charging) state.leave() else state
    is StandEvent.Blocked -> state.blockedNow(event.on)
    is StandEvent.AutoSetting -> state.copy(auto = event.on)
    StandEvent.IdleReached -> state.copy(idle = true)
}

private fun StandState.leave() = copy(on = false, entry = null)

private fun StandState.ownerLeave() = copy(on = false, entry = null, idle = false)

private fun StandState.enterWith(entry: StandEntry) = copy(on = true, entry = entry)

private fun StandState.touch() = copy(idle = false).let { if (it.on) it.leave() else it }

private fun StandState.hide() = copy(visible = false, idle = false).let { if (it.on) it.leave() else it }

private fun StandState.unplug() = copy(charging = false).let { if (it.on && it.entry == StandEntry.Charger) it.leave() else it }

private fun StandState.blockedNow(blocked: Boolean) = copy(blocked = blocked).let { if (blocked && it.on) it.leave() else it }

private fun standMayEnter(state: StandState): StandState = when {
    !state.on && state.auto && state.charging && state.visible && state.idle && !state.blocked ->
        state.enterWith(StandEntry.Charger)
    else -> state
}