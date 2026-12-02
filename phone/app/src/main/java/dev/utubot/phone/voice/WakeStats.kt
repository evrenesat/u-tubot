package dev.utubot.phone.voice

import dev.utubot.phone.audio.SAMPLE_RATE

private const val MS_PER_SECOND = 1000L

/** What the in-home gate counts: seconds of listening for the wake word, triggers, and triggers that turned out false. */
data class WakeCounts(
    val listeningMs: Long = 0,
    val triggers: Int = 0,
    val falseTriggers: Int = 0,
    val overruns: Int = 0,
    /** Wake words heard while the app was speaking: counted apart, never part of the per-listening-hour numbers. */
    val bargeInTriggers: Int = 0,
    val bargeInFalseTriggers: Int = 0,
) {
    operator fun plus(other: WakeCounts) = WakeCounts(
        listeningMs + other.listeningMs,
        triggers + other.triggers,
        falseTriggers + other.falseTriggers,
        overruns + other.overruns,
        bargeInTriggers + other.bargeInTriggers,
        bargeInFalseTriggers + other.bargeInFalseTriggers,
    )

    val isEmpty: Boolean get() = this == WakeCounts()
}

/**
 * Counters kept by the voice loop; [drain] hands out what was counted since the last call. A trigger is false when its
 * prompt is cancelled or its transcript is empty (the loop decides). Counts only; no audio.
 */
class WakeStats {
    private var listeningSamples = 0L
    private var triggers = 0
    private var falseTriggers = 0
    private var seenOverruns = 0
    private var bargeInTriggers = 0
    private var bargeInFalseTriggers = 0

    @Synchronized
    fun listened(samples: Int) {
        listeningSamples += samples
    }

    @Synchronized
    fun trigger() {
        triggers++
    }

    @Synchronized
    fun falseTrigger() {
        falseTriggers++
    }

    @Synchronized
    fun bargeInTrigger() {
        bargeInTriggers++
    }

    @Synchronized
    fun bargeInFalseTrigger() {
        bargeInFalseTriggers++
    }

    /** [totalOverruns] is the detector's running total; only the growth since the last drain is reported. */
    @Synchronized
    fun drain(totalOverruns: Int = seenOverruns): WakeCounts {
        val counts = WakeCounts(
            listeningMs = listeningSamples * MS_PER_SECOND / SAMPLE_RATE,
            triggers = triggers,
            falseTriggers = falseTriggers,
            overruns = totalOverruns - seenOverruns,
            bargeInTriggers = bargeInTriggers,
            bargeInFalseTriggers = bargeInFalseTriggers,
        )
        listeningSamples = listeningSamples % (SAMPLE_RATE / MS_PER_SECOND)
        triggers = 0
        falseTriggers = 0
        bargeInTriggers = 0
        bargeInFalseTriggers = 0
        seenOverruns = totalOverruns
        return counts
    }
}
