package dev.utubot.phone.voice

/**
 * Counts the idle time of the voice service and hands every change of its [SleepPhase] to [onPhase], once each. The clock, the
 * settings and the three conditions are injected, so a test walks half an hour in one step; a tick that finds the same phase as
 * the one before reports nothing.
 */
class SleepWatch(
    private val settings: () -> VoiceSettings,
    private val clock: () -> Long,
    private val busy: () -> Boolean,
    private val appResumed: () -> Boolean,
    private val charging: () -> Boolean,
    private val onPhase: (SleepPhase) -> Unit,
) {
    /** The last minute the service was used; a tick that finds it busy or the app resumed moves it to now. */
    private var lastUse = clock()

    private var phase = SleepPhase.Active

    fun tick() {
        val value = settings()
        val now = clock()
        val inUse = busy() || appResumed()
        if (inUse) lastUse = now
        val next = sleepPhase(lastUse, now, value.sleepAfterMin, inUse, appResumed(), charging(), value.sleepAwakeWhileCharging)
        if (next == phase) return
        phase = next
        onPhase(next)
    }
}
