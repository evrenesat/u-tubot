package dev.utubot.phone.shell

import dev.utubot.phone.state.backoffMs

/** How many times a renderer kill recreates the page before the shell gives up and leaves the error screen. */
const val RENDERER_RETRY_LIMIT = 5

/** How often the page has failed since the last good load, and whether the error screen is up. */
data class RecoveryState(val failures: Int = 0, val failed: Boolean = false)

/** What happened to the page: its renderer was killed, a load failed, the network came back, the retry wait ended, or the page loaded. */
enum class RecoveryEvent { RendererGone, LoadError, NetworkBack, RetryDue, Loaded }

/** What the shell does about a [RecoveryEvent]: rebuild the page, wait [ms] and try again, try now, or leave the error screen up. */
sealed interface RecoveryAction {
    data object Recreate : RecoveryAction
    data class RetryAfter(val ms: Long) : RecoveryAction
    data object RetryNow : RecoveryAction
    data object GiveUp : RecoveryAction
    data object None : RecoveryAction
}

/** The next state and the action for [event]; a [RecoveryEvent.Loaded] resets the state. */
fun recover(state: RecoveryState, event: RecoveryEvent): Pair<RecoveryState, RecoveryAction> = when (event) {
    RecoveryEvent.RendererGone -> {
        val next = state.copy(failures = state.failures + 1)
        next to if (next.failures <= RENDERER_RETRY_LIMIT) RecoveryAction.Recreate else RecoveryAction.GiveUp
    }
    RecoveryEvent.LoadError -> {
        val next = state.copy(failures = state.failures + 1, failed = true)
        next to RecoveryAction.RetryAfter(backoffMs(next.failures))
    }
    RecoveryEvent.NetworkBack, RecoveryEvent.RetryDue ->
        state to if (state.failed) RecoveryAction.RetryNow else RecoveryAction.None
    RecoveryEvent.Loaded -> RecoveryState() to RecoveryAction.None
}