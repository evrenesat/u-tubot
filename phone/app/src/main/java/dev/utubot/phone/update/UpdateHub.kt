package dev.utubot.phone.update

import android.content.Intent
import android.content.SharedPreferences
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.getAndUpdate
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

    private val confirmFlow = MutableStateFlow<Intent?>(null)

    /** The installer's confirm screen, waiting for the app to show it (in the foreground, when no voice turn is running). */
    val confirm: StateFlow<Intent?> = confirmFlow.asStateFlow()

    fun takeConfirm(): Intent? = confirmFlow.getAndUpdate { null }

    fun offerConfirm(intent: Intent) {
        confirmFlow.value = intent
    }

    fun update(transform: (UpdateStatus) -> UpdateStatus) = statusFlow.update(transform)

    /** Time in the background is measured from the last time the app left the foreground, persisted so a restarted process still knows it. */
    fun backgrounded(prefs: SharedPreferences, now: Long) {
        prefs.edit().putLong(LAST_BACKGROUND_MS, now).apply()
    }

    fun foregrounded(prefs: SharedPreferences) {
        prefs.edit().putLong(LAST_BACKGROUND_MS, NOT_IN_BACKGROUND).apply()
    }

    fun backgroundMs(prefs: SharedPreferences, now: Long): Long =
        backgroundElapsedMs(prefs.getLong(LAST_BACKGROUND_MS, NOT_IN_BACKGROUND), now)

    private const val LAST_BACKGROUND_MS = "last_background_ms"
}
