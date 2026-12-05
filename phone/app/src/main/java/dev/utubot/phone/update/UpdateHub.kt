package dev.utubot.phone.update

import android.content.Context
import android.content.Intent
import android.content.SharedPreferences
import androidx.core.app.NotificationManagerCompat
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
    data object AwaitingConfirm : UpdateState
    data class Failed(val reason: String) : UpdateState
}

data class UpdateStatus(
    val latest: UpdateFeed? = null,
    val lastCheckMs: Long = 0L,
    val state: UpdateState = UpdateState.Idle,
)

/** The questions the main screen asks once per newer version. */
enum class UpdatePrompt { Notifications, InstallPermission }

/** What the update code publishes for the Settings row and the main-screen banner; the background work and the screen share it. */
object UpdateHub {
    private val statusFlow = MutableStateFlow(UpdateStatus())
    val status: StateFlow<UpdateStatus> = statusFlow.asStateFlow()
    private var store: SharedPreferences? = null

    /** Restores the last saved status from [prefs] (once per process) and saves every stable change there after that. */
    @Synchronized
    fun attach(prefs: SharedPreferences) {
        if (store != null) return
        store = prefs
        statusFlow.value = statusFromEntries(prefs.all.mapValues { it.value as? String })
    }

    @Synchronized
    fun update(transform: (UpdateStatus) -> UpdateStatus) {
        statusFlow.update(transform)
        val prefs = store ?: return
        val previous = prefs.all.mapValues { it.value as? String }
        val entries = statusEntries(statusFlow.value, previous)
        val editor = prefs.edit()
        entries.forEach { (key, value) -> if (value == null) editor.remove(key) else editor.putString(key, value) }
        editor.apply()
    }

    private val confirmFlow = MutableStateFlow<Intent?>(null)

    /** The installer's confirm screen, waiting for the app to show it (in the foreground, when no voice turn is running). */
    val confirm: StateFlow<Intent?> = confirmFlow.asStateFlow()

    fun takeConfirm(): Intent? = confirmFlow.getAndUpdate { null }

    fun offerConfirm(intent: Intent) {
        confirmFlow.value = intent
    }

    private val promptFlow = MutableStateFlow<UpdatePrompt?>(null)

    /** The one question the main screen shows now (null for none); it stays until [answerPrompt] records the answer. */
    val prompt: StateFlow<UpdatePrompt?> = promptFlow.asStateFlow()

    fun showPrompt(prompt: UpdatePrompt) {
        promptFlow.value = prompt
    }

    /** Records that the question was answered for this version, so it is not asked again, then closes it. */
    fun answerPrompt(prefs: SharedPreferences, latest: UpdateFeed?) {
        val which = promptFlow.value
        if (which != null && latest != null) {
            prefs.edit().putInt(askedKey(which), latest.versionCode).apply()
        }
        promptFlow.value = null
    }

    /**
     * Opens the one question due for [feed] on the main screen: notifications first (when not allowed), then the install permission
     * (when installs are not allowed). Each is due once per newer version and is recorded only by [answerPrompt].
     */
    fun offerQuestions(context: Context, prefs: SharedPreferences, feed: UpdateFeed) {
        if (promptFlow.value != null) return
        if (!NotificationManagerCompat.from(context).areNotificationsEnabled() && shouldAskNotifications(askedCode(prefs, UpdatePrompt.Notifications), feed)) {
            showPrompt(UpdatePrompt.Notifications)
        } else if (!context.packageManager.canRequestPackageInstalls() && shouldAskPermission(askedCode(prefs, UpdatePrompt.InstallPermission), feed)) {
            showPrompt(UpdatePrompt.InstallPermission)
        }
    }

    /** Time in the background is measured from the last time the app left the foreground, persisted so a restarted process still knows it. */
    fun backgrounded(prefs: SharedPreferences, now: Long) {
        prefs.edit().putLong(LAST_BACKGROUND_MS, now).apply()
    }

    fun foregrounded(prefs: SharedPreferences) {
        prefs.edit().putLong(LAST_BACKGROUND_MS, NOT_IN_BACKGROUND).apply()
    }

    fun backgroundMs(prefs: SharedPreferences, now: Long): Long =
        backgroundElapsedMs(prefs.getLong(LAST_BACKGROUND_MS, NOT_IN_BACKGROUND), now)

    fun askedCode(prefs: SharedPreferences, prompt: UpdatePrompt): Int = prefs.getInt(askedKey(prompt), 0)

    private fun askedKey(prompt: UpdatePrompt): String = when (prompt) {
        UpdatePrompt.Notifications -> NOTIFICATIONS_ASKED_CODE
        UpdatePrompt.InstallPermission -> PERMISSION_ASKED_CODE
    }

    private const val LAST_BACKGROUND_MS = "last_background_ms"
    private const val PERMISSION_ASKED_CODE = "permission_asked_code"
    private const val NOTIFICATIONS_ASKED_CODE = "notifications_asked_code"
}
