package dev.utubot.phone.voice

import android.util.Log

const val PAUSE_REASON_USER = "user"
const val PAUSE_REASON_SILENT = "silent"
const val PAUSE_REASON_COURTESY = "courtesy"

/** How long a pause from the notification or Settings holds the microphone; listening then resumes by itself. */
const val USER_PAUSE_MS = 10 * 60 * 1000L

/** How often the call and screen state is read while the service listens. */
const val COURTESY_POLL_MS = 1_000L

/** The one word the Settings screen, the main page and the notification show for the microphone. */
enum class MicStatus(val key: String, val label: String) {
    Off("off", "off"),
    Listening("listening", "listening"),
    Released("released", "released for another app"),
    UserPaused("paused-by-you", "released (paused by you)"),
    Silent("silent", "silent (another app has priority)"),
    Asleep("asleep", "asleep (tap to wake)"),
}

/**
 * The status the user sees. Sleeping wins over every other value, then a pause that the owner asked for (so it shows while a
 * silence is still on), then a silenced microphone over the other pauses; Stopped and Starting are off.
 */
fun micStatusOf(listen: ListenState, silent: Boolean, pauses: Set<String>, asleep: Boolean = false): MicStatus = when {
    asleep -> MicStatus.Asleep
    listen == ListenState.Stopped || listen == ListenState.Starting -> MicStatus.Off
    PAUSE_REASON_USER in pauses -> MicStatus.UserPaused
    silent -> MicStatus.Silent
    pauses.isNotEmpty() -> MicStatus.Released
    else -> MicStatus.Listening
}

/** Logs every change of the status once, as `mic state listening->released reason=other-app`. */
class MicStatusTracker(private val log: (String) -> Unit = { Log.i(LOG_TAG, it) }) {
    var status: MicStatus = MicStatus.Off
        private set

    fun update(next: MicStatus, reason: String): MicStatus {
        if (next != status) {
            log("mic state ${status.key}->${next.key} reason=$reason")
            status = next
        }
        return status
    }
}

/**
 * Releases the microphone while the phone is in a call, or while the screen is off and the wake word is off (nobody speaks to it
 * then). The owner's setting that allows any release is checked by [VoiceHub.pause], which drops this reason when the setting is off.
 */
fun releaseForCourtesy(inCall: Boolean, screenOn: Boolean, wakeEnabled: Boolean): Boolean = inCall || (!screenOn && !wakeEnabled)

const val AUDIO_MODE_IN_CALL = 2
const val AUDIO_MODE_IN_COMMUNICATION = 3

fun isCallMode(mode: Int): Boolean = mode == AUDIO_MODE_IN_CALL || mode == AUDIO_MODE_IN_COMMUNICATION
