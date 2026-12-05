package dev.utubot.phone.update

import android.content.pm.PackageInstaller
import androidx.work.NetworkType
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

/** The install-permission dialog is shown once for each newer version. */
fun shouldAskPermission(askedCode: Int, feed: UpdateFeed): Boolean = feed.versionCode > askedCode

fun networkFor(wifiOnly: Boolean): NetworkType = if (wifiOnly) NetworkType.UNMETERED else NetworkType.CONNECTED

/** "Check now" asks once before a download over mobile data: only when Wi-Fi only is on and no unmetered network is up. */
fun needsMobileConfirm(wifiOnly: Boolean, unmeteredNow: Boolean): Boolean = wifiOnly && !unmeteredNow

/** What the notification tap does: ask first when a download over mobile data needs the user's word, else run with the setting. */
sealed interface TapAction {
    data object Ask : TapAction
    data class Run(val wifiOnly: Boolean) : TapAction
}

fun tapAction(wifiOnly: Boolean, unmeteredNow: Boolean): TapAction =
    if (needsMobileConfirm(wifiOnly, unmeteredNow)) TapAction.Ask else TapAction.Run(wifiOnly)

/** Every install asks the user through the system prompt; an update never goes through without a confirm. */
fun sessionUserAction(): Int = PackageInstaller.SessionParams.USER_ACTION_REQUIRED
