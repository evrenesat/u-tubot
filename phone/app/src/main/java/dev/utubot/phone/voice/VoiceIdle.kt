package dev.utubot.phone.voice

enum class IdleAction { Stay, Shutdown, Reopen }

/**
 * What the voice service does when its loop is not capturing: after a capture ends, and when a pause starts or ends.
 * A silent microphone keeps the service up for its retry (the retry is judged by its frames). Any other pause shuts the service
 * down unless the wake word is on. The wake word turned off mid-recording (stopWhenIdle) shuts down; turned on mid-recording
 * (reopenWhenIdle) reopens once nothing else holds the microphone.
 */
fun idleAction(
    captureRunning: Boolean,
    wakeEnabled: Boolean,
    stopWhenIdle: Boolean,
    reopenWhenIdle: Boolean,
    silenced: Boolean,
    otherPauses: Set<String>,
): IdleAction {
    if (captureRunning) return IdleAction.Stay
    return when {
        stopWhenIdle -> IdleAction.Shutdown
        otherPauses.isNotEmpty() -> if (wakeEnabled) IdleAction.Stay else IdleAction.Shutdown
        silenced -> IdleAction.Stay
        !wakeEnabled -> IdleAction.Shutdown
        reopenWhenIdle -> IdleAction.Reopen
        else -> IdleAction.Stay
    }
}
