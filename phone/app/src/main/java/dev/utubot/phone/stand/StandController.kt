package dev.utubot.phone.stand

import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch

/**
 * Runs [standNext] for the phone: every event goes through the policy, the state it gives is published, and a change of the
 * stand is logged once. It owns the one idle timer: the app coming back, a touch, the charger going in and every leave of the
 * stand start it again, the app going away cancels it, and after [idleMs] with no restart it sends [StandEvent.IdleReached] to
 * itself, so the automatic entry of the policy waits for the phone to sit still.
 */
class StandController(
    private val scope: CoroutineScope,
    private val idleMs: Long = STAND_IDLE_MS,
    private val log: (String) -> Unit = {},
) {
    private val published = MutableStateFlow(StandState())

    /** What the stand rule holds now: whether it is on, by what, and what the phone is doing around it. */
    val state: StateFlow<StandState> = published.asStateFlow()

    private var timer: Job? = null

    fun send(event: StandEvent) {
        val before = published.value
        val after = standNext(before, event)
        published.value = after
        if (before.on != after.on) log(changeLine(event, before, after))
        when {
            event == StandEvent.AppHidden -> cancelTimer()
            event == StandEvent.AppVisible || event == StandEvent.Touch || event == StandEvent.ChargerOn ||
                (before.on && !after.on) -> restartTimer()
        }
    }

    /** The line a change of the stand logs: the event, whether the stand came on or went off, and the entry it stands by. */
    private fun changeLine(event: StandEvent, before: StandState, after: StandState): String {
        val entry = if (after.on) after.entry else before.entry
        return "stand: $event -> ${if (after.on) "on" else "off"} ($entry)"
    }

    private fun restartTimer() {
        cancelTimer()
        timer = scope.launch {
            delay(idleMs)
            send(StandEvent.IdleReached)
        }
    }

    private fun cancelTimer() {
        timer?.cancel()
        timer = null
    }
}