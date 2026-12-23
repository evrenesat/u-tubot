package dev.utubot.phone.voice

import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.launch

enum class IdleAction { Stay, Shutdown, Reopen }

/**
 * What the voice service does when its loop is not capturing: after a capture ends, when a pause starts or ends, and when a
 * tap that started the service is answered. A silent microphone keeps the service up for its retry (the retry is judged by its
 * frames). Any other pause shuts the service down unless the wake word is on. A tap still undelivered holds the decision off.
 * The wake word turned off mid-recording (stopWhenIdle) shuts down; turned on mid-recording (reopenWhenIdle) reopens once
 * nothing else holds the microphone.
 */
fun idleAction(
    captureRunning: Boolean,
    wakeEnabled: Boolean,
    stopWhenIdle: Boolean,
    reopenWhenIdle: Boolean,
    silenced: Boolean,
    otherPauses: Set<String>,
    tapPending: Boolean = false,
): IdleAction {
    if (captureRunning || tapPending) return IdleAction.Stay
    return when {
        stopWhenIdle -> IdleAction.Shutdown
        otherPauses.isNotEmpty() -> if (wakeEnabled) IdleAction.Stay else IdleAction.Shutdown
        silenced -> IdleAction.Stay
        !wakeEnabled -> IdleAction.Shutdown
        reopenWhenIdle -> IdleAction.Reopen
        else -> IdleAction.Stay
    }
}

/** The inputs of [idleAction] as the service holds them when it decides. */
data class IdleInputs(
    val captureRunning: Boolean,
    val wakeEnabled: Boolean,
    val stopWhenIdle: Boolean,
    val reopenWhenIdle: Boolean,
    val silenced: Boolean,
)

/**
 * The service's idle decision and the three things that ask for it: the end of a capture (the service calls [settle]), a pause
 * that starts or ends ([watchPauses]), and a tap the loop refuses ([tapRefused]). A tap that started the service is pending
 * from [tapStarted] until the loop has answered it ([tapDelivered]), so a pause that arrives first does not shut the service
 * down before the tap can show its message. A refusal is shown first and the service settles after it.
 */
class ServiceIdle(
    private val scope: CoroutineScope,
    private val pauses: StateFlow<Set<String>>,
    private val inputs: () -> IdleInputs,
    private val act: (IdleAction) -> Unit,
) {
    @Volatile private var tapPending = false

    fun tapStarted() {
        tapPending = true
    }

    fun tapDelivered() {
        tapPending = false
    }

    fun tapRefused() {
        tapPending = false
        scope.launch { settle() }
    }

    fun settle() {
        val now = inputs()
        act(
            idleAction(
                captureRunning = now.captureRunning,
                wakeEnabled = now.wakeEnabled,
                stopWhenIdle = now.stopWhenIdle,
                reopenWhenIdle = now.reopenWhenIdle,
                silenced = now.silenced,
                otherPauses = pauses.value - PAUSE_REASON_SILENT,
                tapPending = tapPending,
            ),
        )
    }

    /** Starts the pause watch as one of the loop's session jobs; the service calls only this, so the wiring is tested. */
    fun attach(session: (suspend CoroutineScope.() -> Unit) -> Unit) = session { watchPauses() }

    /** Settles whenever the set of held pauses changes. A pause already held when this starts counts as a change. */
    private suspend fun watchPauses() {
        var previous: Set<String> = emptySet()
        pauses.collect { held ->
            if (held == previous) return@collect
            previous = held
            settle()
        }
    }
}
