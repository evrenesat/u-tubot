package dev.utubot.phone.update

import android.content.Context
import android.content.Intent
import android.content.SharedPreferences
import androidx.core.app.NotificationManagerCompat
import dev.utubot.phone.BuildConfig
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

    /**
     * Restores the last saved status against the installed version (once per process) and saves every stable change after that.
     * Every process that can record a result (the app, the worker, the install receiver) calls this first.
     */
    @Synchronized
    fun attach(context: Context) {
        if (store != null) return
        val prefs = context.getSharedPreferences(UPDATE_PREFS, Context.MODE_PRIVATE)
        store = prefs
        statusFlow.value = statusFromEntries(prefs.all.mapValues { it.value as? String }, BuildConfig.VERSION_CODE)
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

    /**
     * Records that the question was answered, so it is not asked again for this version (notifications: never again), closes it,
     * and opens the next one due: the install question follows the notification question. "Not now" on the install question
     * also drops an install that was waiting for it.
     */
    fun answerPrompt(context: Context, prefs: SharedPreferences, latest: UpdateFeed?, allowed: Boolean) {
        val which = promptFlow.value
        promptFlow.value = null
        if (which == UpdatePrompt.InstallPermission && !allowed) setPendingInstall(prefs, false)
        if (which != null && latest != null) {
            prefs.edit().putInt(askedKey(which), latest.versionCode).apply()
            offerQuestions(context, prefs, latest)
        }
    }

    /**
     * Opens the one question due for [feed] on the main screen: notifications first (when not allowed, asked once), then the install
     * permission (when installs are not allowed, asked once per newer version). The answer is recorded only by [answerPrompt].
     */
    fun offerQuestions(context: Context, prefs: SharedPreferences, feed: UpdateFeed) {
        if (promptFlow.value != null) return
        nextQuestion(context, prefs, feed)?.let { showPrompt(it) }
    }

    /** The question due now for [feed], or null. */
    private fun nextQuestion(context: Context, prefs: SharedPreferences, feed: UpdateFeed): UpdatePrompt? = when {
        !NotificationManagerCompat.from(context).areNotificationsEnabled() &&
            shouldAskNotifications(askedCode(prefs, UpdatePrompt.Notifications)) -> UpdatePrompt.Notifications
        !context.packageManager.canRequestPackageInstalls() &&
            shouldAskPermission(askedCode(prefs, UpdatePrompt.InstallPermission), feed) -> UpdatePrompt.InstallPermission
        else -> null
    }

    /** An install waiting for the install permission: it continues when the app is resumed with the permission granted. */
    fun pendingInstall(prefs: SharedPreferences): Boolean = prefs.getBoolean(PENDING_INSTALL, false)

    fun setPendingInstall(prefs: SharedPreferences, pending: Boolean) {
        prefs.edit().putBoolean(PENDING_INSTALL, pending).apply()
    }

    /** True once the app has launched the system notification prompt, so a later "Allow" on Android 13+ knows the prompt has been used. */
    fun notificationsRequested(prefs: SharedPreferences): Boolean = prefs.getBoolean(NOTIFICATIONS_REQUESTED, false)

    fun markNotificationsRequested(prefs: SharedPreferences) {
        prefs.edit().putBoolean(NOTIFICATIONS_REQUESTED, true).apply()
    }

    /** The microphone flow launches the notification prompt only where it exists: Android 13 and later. */
    fun markNotificationsRequestedForMic(prefs: SharedPreferences, sdk: Int) {
        if (sdk >= NOTIFICATION_PERMISSION_SDK) markNotificationsRequested(prefs)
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
    private const val NOTIFICATIONS_REQUESTED = "notifications_requested"
    private const val PENDING_INSTALL = "pending_install"
    private const val PERMISSION_ASKED_CODE = "permission_asked_code"
    private const val NOTIFICATIONS_ASKED_CODE = "notifications_asked_code"
}
