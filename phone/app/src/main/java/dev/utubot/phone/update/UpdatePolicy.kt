package dev.utubot.phone.update

import android.content.pm.PackageInstaller
import androidx.work.NetworkType
import dev.utubot.phone.voice.VoiceState

const val CHECK_INTERVAL_HOURS = 6L
const val FIRST_CHECK_DELAY_S = 60L
const val INSTALL_RETRY_MS = 10 * 60_000L
const val BACKGROUND_BEFORE_INSTALL_MS = 30_000L

/** The voice loop is busy while it records, transcribes, asks or speaks; an install must not cut any of these. */
fun loopBusy(state: VoiceState): Boolean =
    state == VoiceState.Recording || state == VoiceState.Transcribing ||
        state == VoiceState.Asking || state == VoiceState.Speaking

/** The one rule for every install path (automatic, Check now, notification tap, the confirm prompt): never during a voice turn. */
fun mayInstallNow(state: VoiceState): Boolean = !loopBusy(state)

fun canInstallNow(loopBusy: Boolean, backgroundMs: Long): Boolean =
    !loopBusy && backgroundMs >= BACKGROUND_BEFORE_INSTALL_MS

/** One notification per version: a feed newer than the last version notified is announced, the same one never again. */
fun shouldNotify(notifiedCode: Int, feed: UpdateFeed): Boolean = feed.versionCode > notifiedCode

fun networkFor(wifiOnly: Boolean): NetworkType = if (wifiOnly) NetworkType.UNMETERED else NetworkType.CONNECTED

/** Every install asks the user through the system prompt; an update never goes through without a confirm. */
fun sessionUserAction(): Int = PackageInstaller.SessionParams.USER_ACTION_REQUIRED
