package dev.utubot.phone.voice

/** The three states of the wake word: listening, paused until a stored wall-clock time, or off. */
sealed interface WakeMode {
    data object On : WakeMode
    data class PausedUntil(val atMs: Long) : WakeMode
    data object Off : WakeMode
}

/** Off wins over a pause; a future time pauses listening; a past time or 0 is on. */
fun wakeModeOf(wakeEnabled: Boolean, pausedUntilMs: Long, nowMs: Long): WakeMode = when {
    !wakeEnabled -> WakeMode.Off
    pausedUntilMs > nowMs -> WakeMode.PausedUntil(pausedUntilMs)
    else -> WakeMode.On
}

/** How long the pause still holds from [nowMs]; never below 0. */
fun remainingPauseMs(untilMs: Long, nowMs: Long): Long = (untilMs - nowMs).coerceAtLeast(0)
