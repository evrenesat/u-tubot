package dev.utubot.phone.voice

import android.util.Log

enum class ListenState { Stopped, Starting, Listening, Capturing, Paused }

/**
 * The one owner of the microphone's lifecycle in the process. The app launch, the mic tap, the Settings toggle and the release of a
 * pause all ask it; it opens the capture at most once per stop and closes it once per stop. Every transition is logged once with its
 * reason in `UtubotVoice`, so a second capture shows up in logcat as a second start.
 */
class ListeningMachine(
    private val open: (reason: String) -> Unit,
    private val close: () -> Unit,
    private val log: (String) -> Unit = { Log.i(LOG_TAG, it) },
) {
    private val lock = Any()
    private var state = ListenState.Stopped

    val current: ListenState get() = synchronized(lock) { state }

    /** Stopped to Starting: opens once. Anything else is refused and logged, so a second start never creates a second capture. */
    fun requestStart(reason: String): Boolean = synchronized(lock) {
        if (state != ListenState.Stopped) {
            log("listen: ${state.name} already, start ($reason) ignored")
            return false
        }
        move(ListenState.Starting, reason)
        open(reason)
        true
    }

    /** Starting to Listening, once the capture and the loop run. */
    fun opened(reason: String = "running") = synchronized(lock) {
        if (state == ListenState.Starting) move(ListenState.Listening, reason)
    }

    /** Any state to Stopped: closes once. A stop while already stopped does nothing. */
    fun requestStop(reason: String): Boolean = synchronized(lock) {
        if (state == ListenState.Stopped) return false
        move(ListenState.Stopped, reason)
        close()
        true
    }

    /** Listening and Capturing follow the voice loop: a prompt that starts or ends is one transition each. */
    fun loop(capturing: Boolean, reason: String) = synchronized(lock) {
        when {
            state == ListenState.Listening && capturing -> move(ListenState.Capturing, reason)
            state == ListenState.Capturing && !capturing -> move(ListenState.Listening, reason)
        }
    }

    /** The microphone is given up (a text field dictates, another app records) or taken back. */
    fun paused(on: Boolean, reason: String) = synchronized(lock) {
        when {
            on && (state == ListenState.Listening || state == ListenState.Capturing) -> move(ListenState.Paused, reason)
            !on && state == ListenState.Paused -> move(ListenState.Listening, reason)
        }
    }

    private fun move(next: ListenState, reason: String) {
        log("listen: ${state.name} -> ${next.name} ($reason)")
        state = next
    }
}
