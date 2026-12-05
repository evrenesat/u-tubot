package dev.utubot.phone.update

import android.content.pm.PackageInstaller
import dev.utubot.phone.voice.VoiceState

const val CHECK_INTERVAL_HOURS = 6L
const val FIRST_CHECK_DELAY_S = 60L
const val INSTALL_RETRY_MS = 10 * 60_000L
const val BACKGROUND_BEFORE_INSTALL_MS = 30_000L

/**
 * The voice loop is busy while a turn is open: it records, holds a draft waiting to be sent, transcribes, asks or speaks.
 * Every update path (feed check, download, install) waits for the turn to end: the turn owns the microphone and the network.
 */
fun loopBusy(state: VoiceState): Boolean =
    state == VoiceState.Recording || state == VoiceState.Draft || state == VoiceState.Transcribing ||
        state == VoiceState.Asking || state == VoiceState.Speaking

/** The one gate for every path (automatic, Check now, notification tap, the confirm prompt). */
fun mayInstallNow(state: VoiceState): Boolean = !loopBusy(state)

/** Automatic installs also wait until the app has been in the background for [BACKGROUND_BEFORE_INSTALL_MS]; a manual one does not. */
fun installAllowed(state: VoiceState, manual: Boolean, backgroundMs: Long): Boolean =
    mayInstallNow(state) && (manual || backgroundMs >= BACKGROUND_BEFORE_INSTALL_MS)

/** The Settings text when the app may not install packages yet. */
const val INSTALL_PERMISSION_TEXT = "allow installs from this app to install updates"

/** The stored value meaning "the app is in the foreground" (no background start is recorded). */
const val NOT_IN_BACKGROUND = -1L

/** Milliseconds since the app left the foreground at [lastBackgroundMs]; 0 when it is in the foreground. Survives a process restart. */
fun backgroundElapsedMs(lastBackgroundMs: Long, now: Long): Long =
    if (lastBackgroundMs == NOT_IN_BACKGROUND) 0L else (now - lastBackgroundMs).coerceAtLeast(0L)

/** One notification per version: a feed newer than the last version notified is announced, the same one never again. */
fun shouldNotify(notifiedCode: Int, feed: UpdateFeed): Boolean = feed.versionCode > notifiedCode

/** The install-permission question is asked once for each newer version. */
fun shouldAskPermission(askedCode: Int, feed: UpdateFeed): Boolean = feed.versionCode > askedCode

/** The notification question is asked once for each newer version, only while notifications are not allowed. */
fun shouldAskNotifications(askedCode: Int, feed: UpdateFeed): Boolean = feed.versionCode > askedCode

/** What started an update pass: the schedule, the Settings "Check now" or a notification tap (or the banner's Install). */
enum class UpdatePath(val key: String) {
    Scheduled("scheduled"),
    CheckNow("check_now"),
    Tap("tap");

    companion object {
        fun fromKey(key: String?): UpdatePath = entries.firstOrNull { it.key == key } ?: Scheduled
    }
}

/**
 * Whether the APK download may start now. A feed check never waits for Wi-Fi; only the download does. With "Only on Wi-Fi"
 * on, it needs an unmetered network, or the user's yes for this one manual check (never for a scheduled pass).
 */
fun downloadAllowed(path: UpdatePath, wifiOnly: Boolean, mobileOk: Boolean, unmeteredNow: Boolean): Boolean =
    !wifiOnly || unmeteredNow || (path != UpdatePath.Scheduled && mobileOk)

/** "Check now" asks once before a download over mobile data: only when Wi-Fi only is on and no unmetered network is up. */
fun needsMobileConfirm(wifiOnly: Boolean, unmeteredNow: Boolean): Boolean = wifiOnly && !unmeteredNow

/** The Settings and log text of a failed check or download: with no connection it says so, not the socket error. */
fun failureText(reason: String, online: Boolean): String = if (online) reason else NO_CONNECTION_TEXT

const val NO_CONNECTION_TEXT = "No connection"

/** The main-screen banner text, or null while the banner stays hidden (no update waiting, or a voice turn is running). */
fun bannerText(state: UpdateState, latest: UpdateFeed?, voice: VoiceState): String? {
    if (loopBusy(voice)) return null
    val name = latest?.versionName ?: return null
    return when (state) {
        UpdateState.Available -> "Update $name available"
        UpdateState.Ready -> "Update $name ready"
        else -> null
    }
}

/** What the notification tap does: ask first when a download over mobile data needs the user's word, else run with the setting. */
sealed interface TapAction {
    data object Ask : TapAction
    data object Run : TapAction
}

fun tapAction(wifiOnly: Boolean, unmeteredNow: Boolean): TapAction =
    if (needsMobileConfirm(wifiOnly, unmeteredNow)) TapAction.Ask else TapAction.Run

/** Every install asks the user through the system prompt; an update never goes through without a confirm. */
fun sessionUserAction(): Int = PackageInstaller.SessionParams.USER_ACTION_REQUIRED
