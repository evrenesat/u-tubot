package dev.utubot.phone.voice

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class WakeMeterTest {
    @Test
    fun rmsAndPeakOfRawSamples() {
        val meter = WakeMeter()
        meter.frame(shortArrayOf(3000, -4000, 0, 0))
        val levels = meter.logWindow()
        assertEquals(4L, levels.samples)
        assertEquals(4000, levels.peak)
        assertEquals(Math.sqrt((9_000_000.0 + 16_000_000.0) / 4), levels.rms, 1e-6)
    }

    @Test
    fun theCountOnlyCountsTheFirstSamples() {
        val meter = WakeMeter()
        meter.frame(shortArrayOf(100, 200, 9000), count = 2)
        val levels = meter.logWindow()
        assertEquals(2L, levels.samples)
        assertEquals(200, levels.peak)
    }

    @Test
    fun theBestScoreIsTheMaximumSeenInTheWindow() {
        val meter = WakeMeter()
        meter.score(0.1f)
        meter.score(0.37f)
        meter.score(0.2f)
        assertEquals(0.37f, meter.logWindow().bestScore, 0f)
    }

    @Test
    fun theLogWindowAndTheScreenWindowAreTakenSeparately() {
        val meter = WakeMeter()
        meter.frame(shortArrayOf(500))
        meter.score(0.5f)
        assertEquals(0.5f, meter.tick().bestScore, 0f)
        val log = meter.logWindow()
        assertEquals("the screen took its window, the log keeps its own", 0.5f, log.bestScore, 0f)
        assertEquals(500, log.peak)
    }

    @Test
    fun aTakenWindowStartsEmpty() {
        val meter = WakeMeter()
        meter.frame(shortArrayOf(1000))
        meter.score(0.9f)
        meter.logWindow()
        val empty = meter.logWindow()
        assertEquals(0L, empty.samples)
        assertEquals(0f, empty.bestScore, 0f)
        assertEquals(0, empty.peak)
        assertEquals(0.0, empty.rms, 0.0)
    }

    @Test
    fun theTextShowsRmsPeakAndBestScore() {
        assertEquals("rms 12, peak 340, best score 0.251", wakeLevelsText(WakeLevels(12.4, 340, 0.2512f, 10)))
    }

    @Test
    fun theScreenWindowStartsAtTheLastTickNotTheSessionStart() {
        val meter = WakeMeter()
        meter.frame(ShortArray(1) { 20_000 })
        meter.tick()
        meter.frame(shortArrayOf(100))
        assertEquals(100, meter.tick().peak)
    }

    @Test
    fun theLogLineNamesTheSourceAndTheLiveGain() {
        val line = levelsLogLine(WakeLevels(12.0, 340, 0.25f, 10), 2.5f, MicSource.Unprocessed)
        assertTrue(line, line.contains("source Unprocessed"))
        assertTrue(line, line.contains("gain 2.5"))
        assertEquals("wake levels (5 s): rms 12, peak 340, best score 0.250, gain 2.5, source Unprocessed", line)
    }

    @Test
    fun aDetectorReportsItsScoresToTheMeter() {
        val scorer = ScriptedScorer(ArrayDeque(listOf(0.1f, 0.6f, 0.3f)))
        val meter = WakeMeter()
        val detector = OpenWakeWordDetector(scorer, WakeWordFixtures.meta)
        detector.meter = meter
        repeat(3) { detector.feed(ShortArray(CHUNK_SAMPLES)) }
        assertEquals(0.6f, meter.logWindow().bestScore, 0f)
    }
}

class WakeMeterHoldTest {
    private var now = 0L
    private val meter = WakeMeter { now }
    private fun ms(v: Long) = v * 1_000_000L

    @Test
    fun aFlashOfTheWakeWordStaysReadableForThreeSeconds() {
        now = ms(0)
        meter.score(0.6f)
        now = ms(400)
        assertEquals(0.6f, meter.tick().bestScore, 0f)
        now = ms(2_900)
        assertEquals(0.6f, meter.tick().bestScore, 0f)
        now = ms(3_100)
        assertEquals("after the hold the line shows no score", 0f, meter.tick().bestScore, 0f)
    }

    @Test
    fun aHigherScoreRestartsTheHold() {
        now = ms(0)
        meter.score(0.3f)
        now = ms(2_000)
        meter.score(0.5f)
        now = ms(4_000)
        assertEquals(0.5f, meter.tick().bestScore, 0f)
    }

    @Test
    fun aLowerScoreDoesNotReplaceTheHeldBest() {
        now = ms(0)
        meter.score(0.7f)
        now = ms(1_000)
        meter.score(0.2f)
        now = ms(2_500)
        assertEquals(0.7f, meter.tick().bestScore, 0f)
    }
}
