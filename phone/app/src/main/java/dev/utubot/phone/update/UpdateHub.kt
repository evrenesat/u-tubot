package dev.utubot.phone.update

import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update

sealed interface UpdateState {
    data object Idle : UpdateState
    data object Checking : UpdateState
    data object UpToDate : UpdateState
    data object Available : UpdateState
    data class Downloading(val percent: Int) : UpdateState
    data object Ready : UpdateState
    data object Installing : UpdateState
    data class Failed(val reason: String) : UpdateState
}

data class UpdateStatus(
    val latest: UpdateFeed? = null,
    val lastCheckMs: Long = 0L,
    val state: UpdateState = UpdateState.Idle,
)

/** What the update code publishes for the Settings row; the background work and the screen share it. */
object UpdateHub {
    private val statusFlow = MutableStateFlow(UpdateStatus())
    val status: StateFlow<UpdateStatus> = statusFlow.asStateFlow()

    @Volatile private var backgroundSince: Long? = System.currentTimeMillis()

    fun update(transform: (UpdateStatus) -> UpdateStatus) = statusFlow.update(transform)

    fun backgrounded(now: Long) {
        backgroundSince = now
    }

    fun foregrounded() {
        backgroundSince = null
    }

    fun backgroundMs(now: Long): Long = backgroundSince?.let { now - it } ?: 0L
}
