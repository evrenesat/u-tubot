package dev.utubot.phone.voice

/** The sleep phase of the voice service: listening as usual, warning of an upcoming sleep, or asleep. */
enum class SleepPhase { Active, Warning, Sleeping }

/** The default idle minutes before the app sleeps (UTB-984: half an hour everywhere). */
const val DEFAULT_SLEEP_AFTER_MIN = 30

/** The idle minutes the user can pick; [SLEEP_NEVER] is offered as "Never" in the settings screen. */
val SLEEP_CHOICES_MIN = listOf(5, 15, 30, 60, 120)

/** The stored value of "Never": the app never sleeps on its own. */
const val SLEEP_NEVER = 0

/** How long before sleep the warning shows (the last minute of idle). */
const val SLEEP_WARNING_MS = 60_000L

/** A stored choice that is not [SLEEP_NEVER] and not one of [SLEEP_CHOICES_MIN] reads as [DEFAULT_SLEEP_AFTER_MIN]. */
fun clampSleepAfter(min: Int): Int =
    if (min == SLEEP_NEVER || min in SLEEP_CHOICES_MIN) min else DEFAULT_SLEEP_AFTER_MIN

/** The Settings label of an idle choice: "Never" at [SLEEP_NEVER], an hour and two hours by name, minutes for the rest. */
fun sleepChoiceLabel(min: Int): String = when (min) {
    SLEEP_NEVER -> "Never"
    60 -> "1 hour"
    120 -> "2 hours"
    else -> "$min min"
}

/**
 * The sleep phase for the idle rule. `Active` when never set to sleep, while a turn is busy, while the app is on
 * screen, while charging with "stay awake while charging" on, or when the clock went backwards; otherwise the idle
 * time against the limit decides: `Sleeping` at the limit, `Warning` in the last [SLEEP_WARNING_MS], else `Active`.
 */
fun sleepPhase(
    lastUseMs: Long,
    nowMs: Long,
    afterMin: Int,
    busy: Boolean,
    appResumed: Boolean,
    charging: Boolean,
    awakeWhileCharging: Boolean,
): SleepPhase {
    if (afterMin == SLEEP_NEVER) return SleepPhase.Active
    if (busy || appResumed || (charging && awakeWhileCharging)) return SleepPhase.Active
    if (nowMs < lastUseMs) return SleepPhase.Active
    val idle = nowMs - lastUseMs
    val limit = afterMin * 60_000L
    return when {
        idle >= limit -> SleepPhase.Sleeping
        idle >= limit - SLEEP_WARNING_MS -> SleepPhase.Warning
        else -> SleepPhase.Active
    }
}