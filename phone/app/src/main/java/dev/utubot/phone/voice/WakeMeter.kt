package dev.utubot.phone.voice

import java.util.Locale
import kotlin.math.abs
import kotlin.math.sqrt

/** The Settings line holds the best wake score this long, so a short "hey jarvis" flash can still be read. */
const val SCORE_HOLD_NS = 3_000_000_000L

/** What the microphone and the wake word did over a window: RMS and peak of the raw PCM16 samples, and the best wake score. */
data class WakeLevels(val rms: Double, val peak: Int, val bestScore: Float, val samples: Long)

private class LevelWindow {
    private var sumSquares = 0.0
    private var samples = 0L
    private var peak = 0
    private var best = 0f

    fun frame(frame: ShortArray, count: Int) {
        for (i in 0 until count) {
            val value = frame[i].toInt()
            sumSquares += value.toDouble() * value
            val magnitude = abs(value)
            if (magnitude > peak) peak = magnitude
        }
        samples += count
    }

    fun score(value: Float) {
        if (value > best) best = value
    }

    fun take(): WakeLevels {
        val levels = WakeLevels(if (samples == 0L) 0.0 else sqrt(sumSquares / samples), peak, best, samples)
        sumSquares = 0.0
        samples = 0
        peak = 0
        best = 0f
        return levels
    }
}

/**
 * Counts the microphone level and the best wake score in two independent windows: [tick] hands out the window the
 * Settings line shows (about 2 Hz), [logWindow] the one the device log reports every few seconds. Raw samples only, before any gain.
 */
class WakeMeter(private val nanoClock: () -> Long = System::nanoTime) {
    private val screen = LevelWindow()
    private val log = LevelWindow()
    private var heldBest = 0f
    private var heldAt = 0L

    @Synchronized
    fun frame(frame: ShortArray, count: Int = frame.size) {
        screen.frame(frame, count)
        log.frame(frame, count)
    }

    @Synchronized
    fun score(value: Float) {
        val now = nanoClock()
        if (value >= heldBest || !heldFresh(now)) {
            heldBest = value
            heldAt = now
        }
        screen.score(value)
        log.score(value)
    }

    /** The levels since the last tick; the best score is held for [SCORE_HOLD_NS] after it was reached (0 once it has passed). */
    @Synchronized
    fun tick(): WakeLevels {
        val now = nanoClock()
        val best = if (heldFresh(now)) heldBest else 0f
        return screen.take().copy(bestScore = best)
    }

    private fun heldFresh(now: Long) = now - heldAt < SCORE_HOLD_NS

    @Synchronized
    fun logWindow(): WakeLevels = log.take()
}

/** The levels as one short line, for the Settings line and the device log. */
fun wakeLevelsText(levels: WakeLevels): String =
    String.format(Locale.ROOT, "rms %.0f, peak %d, best score %.3f", levels.rms, levels.peak, levels.bestScore)

/** The device log line for one window: the levels, the live input gain and the source that opened. */
fun levelsLogLine(levels: WakeLevels, gain: Float, source: MicSource): String =
    "wake levels (5 s): ${wakeLevelsText(levels)}, gain $gain, source ${source.name}"
