package dev.utubot.phone.update

import android.content.pm.PackageInstaller
import dev.utubot.phone.voice.VoiceState

const val CHECK_INTERVAL_HOURS = 6L
const val FIRST_CHECK_DELAY_S = 60L
const val INSTALL_RETRY_MS = 10 * 60_000L
const val BACKGROUND_BEFORE_INSTALL_MS = 30_000L

/**
 * The voice loop is busy while a turn is open: it records, transcribes or speaks.
 * Every update path (feed check, download, install) waits for the turn to end: the turn owns the microphone and the network.
 */
fun loopBusy(state: VoiceState): Boolean =
    state == VoiceState.Recording || state == VoiceState.Transcribing || state == VoiceState.Speaking

/** The one gate for every path (automatic, Check now, notification tap, the confirm prompt); the stand holds every one. */
fun mayInstallNow(state: VoiceState, standOn: Boolean = false): Boolean = !standOn && !loopBusy(state)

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

/** The notification question is asked once, ever (the stored code is 0 until it is answered), and only while notifications are not allowed. */
fun shouldAskNotifications(askedCode: Int): Boolean = askedCode == 0

/** Android 13 (API 33) is the first release with a runtime notification permission. */
const val NOTIFICATION_PERMISSION_SDK = 33

/** "Allow" on the notification question: the system prompt, or the app's notification page where the prompt cannot appear. */
enum class NotificationAction { Request, OpenSettings }

/** Before Android 13 there is no prompt to show, and after the first request on 13+ the system stops showing it: the page opens instead. */
fun notificationAction(sdk: Int, requestedBefore: Boolean): NotificationAction =
    if (sdk < NOTIFICATION_PERMISSION_SDK || requestedBefore) NotificationAction.OpenSettings else NotificationAction.Request

/** True when a feed is known and names a build newer than [installed]. */
fun newerKnown(feed: UpdateFeed?, installed: Int): Boolean = feed != null && isNewer(feed, installed)

/** A notification tap runs its pass only once: not for a restored Activity, a launch from history, or an intent already acted on. */
fun tapShouldRun(hasInstallExtra: Boolean, alreadyConsumed: Boolean, restored: Boolean, fromHistory: Boolean): Boolean =
    hasInstallExtra && !alreadyConsumed && !restored && !fromHistory

/** What started an update pass: the schedule, the Settings "Check now" or a notification tap (or the banner's Install). */
enum class UpdatePath(val key: String) {
    Scheduled("scheduled"),
    CheckNow("check_now"),
    Tap("tap");

    companion object {
        fun fromKey(key: String?): UpdatePath = entries.firstOrNull { it.key == key } ?: Scheduled
    }
}

/** The worker waits for the network instead of downloading when there is no verified APK yet and the download is not allowed now. */
fun downloadWaits(cached: Boolean, path: UpdatePath, wifiOnly: Boolean, mobileOk: Boolean, unmeteredNow: Boolean): Boolean =
    !cached && !downloadAllowed(path, wifiOnly, mobileOk, unmeteredNow)

/**
 * Whether the APK download may start now. A feed check never waits for Wi-Fi; only the download does. With "Only on Wi-Fi"
 * on, it needs an unmetered network, or the user's yes for this one manual check (never for a scheduled pass).
 */
fun downloadAllowed(path: UpdatePath, wifiOnly: Boolean, mobileOk: Boolean, unmeteredNow: Boolean): Boolean =
    !wifiOnly || unmeteredNow || (path != UpdatePath.Scheduled && mobileOk)

/**
 * "Check now" and Install ask once before a download over mobile data: only when Wi-Fi only is on, no unmetered network is up,
 * and no verified APK is already on the phone (an install that needs no download never asks).
 */
fun needsMobileConfirm(wifiOnly: Boolean, unmeteredNow: Boolean, apkCached: Boolean): Boolean = wifiOnly && !unmeteredNow && !apkCached

/** The Settings and log text of a failed check or download: with no connection it says so, not the socket error. */
fun failureText(reason: String, online: Boolean): String = if (online) reason else NO_CONNECTION_TEXT

const val NO_CONNECTION_TEXT = "No connection"

/**
 * The main-screen banner text, or null while the banner stays hidden (no newer version known, or a voice turn is running).
 * The banner stays for every state of a known newer version, a failure included, so the user keeps the Install button and sees why.
 */
fun bannerText(
    state: UpdateState,
    latest: UpdateFeed?,
    voice: VoiceState,
    installed: Int,
    ready: ReadyStrings,
): String? {
    if (loopBusy(voice) || !newerKnown(latest, installed)) return null
    val name = latest?.versionName ?: return null
    return when (state) {
        UpdateState.Ready -> readyText(latest, ready)
        is UpdateState.Downloading -> "Downloading update $name, ${state.percent}%"
        UpdateState.Installing -> "Installing update $name"
        UpdateState.AwaitingConfirm -> "Confirm update $name to install it"
        is UpdateState.Failed -> "Update $name: ${state.reason}"
        else -> "Update $name available"
    }
}

/** What the notification tap does: ask first when a download over mobile data needs the user's word, else run with the setting. */
sealed interface TapAction {
    data object Ask : TapAction
    data object Run : TapAction
}

fun tapAction(wifiOnly: Boolean, unmeteredNow: Boolean, apkCached: Boolean, newerKnown: Boolean = true): TapAction =
    if (!newerKnown) TapAction.Run else if (needsMobileConfirm(wifiOnly, unmeteredNow, apkCached)) TapAction.Ask else TapAction.Run

/** Every install asks the user through the system prompt; an update never goes through without a confirm. */
fun sessionUserAction(): Int = PackageInstaller.SessionParams.USER_ACTION_REQUIRED

/** A second install pass must not start while one is running or waiting for the user's confirm. */
fun mayStartInstall(state: UpdateState): Boolean = state != UpdateState.Installing && state != UpdateState.AwaitingConfirm

/**
 * Whether one pass may install. The pass takes [stateAtStart] when it begins, before it writes Checking, Available,
 * Downloading or Ready; the install step checks that start state, not the state the pass has since overwritten, so an
 * install already running or awaiting confirm stays blocked for the whole pass.
 */
fun mayInstallInPass(stateAtStart: UpdateState, stateNow: UpdateState): Boolean =
    mayStartInstall(stateAtStart) && mayStartInstall(stateNow)

/** The held confirm and its notification are stale once the installer reports anything but a pending user action. */
fun confirmIsStale(status: Int): Boolean = status != PackageInstaller.STATUS_PENDING_USER_ACTION
