package dev.utubot.phone.voice

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class SilenceWatchTest {
    private var clock = 0L

    /** Feeds one frame per [FRAME_MS] for [ms] at the current clock; returns the events that happened. */
    private fun feed(watch: SilenceWatch, zero: Boolean, ms: Long): List<SilenceEvent> {
        val events = mutableListOf<SilenceEvent>()
        var left = ms
        while (left > 0) {
            clock += FRAME_MS
            left -= FRAME_MS
            val event = watch.frame(zero, clock)
            if (event != SilenceEvent.None) events += event
        }
        return events
    }

    @Test
    fun threeSecondsOfZerosSilenceTheMicrophone() {
        val watch = SilenceWatch()
        assertEquals(listOf(SilenceEvent.Silenced), feed(watch, zero = true, ms = SILENCE_WINDOW_MS + FRAME_MS))
        assertTrue(watch.silent)
    }

    @Test
    fun twoSecondsOfZerosAreNotEnough() {
        val watch = SilenceWatch()
        assertEquals(emptyList<SilenceEvent>(), feed(watch, zero = true, ms = SILENCE_WINDOW_MS - 2 * FRAME_MS))
        assertFalse(watch.silent)
    }

    @Test
    fun aSignalFrameBreaksTheRun() {
        val watch = SilenceWatch()
        feed(watch, zero = true, ms = 2_500)
        feed(watch, zero = false, ms = FRAME_MS)
        assertEquals(emptyList<SilenceEvent>(), feed(watch, zero = true, ms = 2_500))
    }

    @Test
    fun aGapLongerThanAFrameBreaksTheRun() {
        val watch = SilenceWatch()
        feed(watch, zero = true, ms = 2_500)
        clock += 5_000
        assertEquals(emptyList<SilenceEvent>(), feed(watch, zero = true, ms = 2_000))
        assertFalse(watch.silent)
    }

    @Test
    fun aLongGapAlsoResetsTheRunOfSignal() {
        val watch = SilenceWatch()
        feed(watch, zero = true, ms = SILENCE_WINDOW_MS + FRAME_MS)
        feed(watch, zero = false, ms = 4_000)
        clock += 10 * 60_000L
        feed(watch, zero = false, ms = FRAME_MS)
        assertEquals(1, watch.silencedCount)
        assertEquals(listOf(SilenceEvent.Silenced), feed(watch, zero = true, ms = SILENCE_WINDOW_MS + FRAME_MS))
        assertEquals(2, watch.silencedCount)
    }

    @Test
    fun aSignalAfterASilenceIsRecovered() {
        val watch = SilenceWatch()
        feed(watch, zero = true, ms = SILENCE_WINDOW_MS + FRAME_MS)
        assertEquals(listOf(SilenceEvent.Recovered), feed(watch, zero = false, ms = FRAME_MS))
        assertFalse(watch.silent)
    }

    @Test
    fun oneFrameOfSignalDoesNotResetTheBackOff() {
        val watch = SilenceWatch()
        feed(watch, zero = true, ms = SILENCE_WINDOW_MS + FRAME_MS)
        clock += watch.retryDelayMs()
        feed(watch, zero = false, ms = FRAME_MS)
        assertEquals(listOf(SilenceEvent.Silenced), feed(watch, zero = true, ms = SILENCE_WINDOW_MS + FRAME_MS))
        assertEquals(2 * SILENCE_RETRY_FIRST_MS, watch.retryDelayMs())
    }

    @Test
    fun aSustainedSignalResetsTheBackOff() {
        val watch = SilenceWatch()
        feed(watch, zero = true, ms = SILENCE_WINDOW_MS + FRAME_MS)
        clock += watch.retryDelayMs()
        feed(watch, zero = true, ms = SILENCE_WINDOW_MS + FRAME_MS)
        assertEquals(2, watch.silencedCount)
        feed(watch, zero = false, ms = SIGNAL_SUSTAIN_MS + FRAME_MS)
        assertEquals(0, watch.silencedCount)
        feed(watch, zero = true, ms = SILENCE_WINDOW_MS + FRAME_MS)
        assertEquals(SILENCE_RETRY_FIRST_MS, watch.retryDelayMs())
    }

    @Test
    fun aSilenceWithinTheSameRunIsReportedOnce() {
        val watch = SilenceWatch()
        feed(watch, zero = true, ms = SILENCE_WINDOW_MS + FRAME_MS)
        assertEquals(1, watch.silencedCount)
        assertEquals(emptyList<SilenceEvent>(), feed(watch, zero = true, ms = 1_000))
    }

    @Test
    fun aRetryThatStaysSilentIsSilencedAgainWithALongerBackOff() {
        val watch = SilenceWatch()
        feed(watch, zero = true, ms = SILENCE_WINDOW_MS + FRAME_MS)
        assertEquals(SILENCE_RETRY_FIRST_MS, watch.retryDelayMs())
        clock += watch.retryDelayMs()
        assertEquals(listOf(SilenceEvent.Silenced), feed(watch, zero = true, ms = SILENCE_WINDOW_MS + FRAME_MS))
        assertEquals(2 * SILENCE_RETRY_FIRST_MS, watch.retryDelayMs())
    }

    @Test
    fun theRetryBackOffStopsAtOneMinute() {
        assertEquals(10_000L, silenceRetryDelayMs(0))
        assertEquals(20_000L, silenceRetryDelayMs(1))
        assertEquals(40_000L, silenceRetryDelayMs(2))
        assertEquals(SILENCE_RETRY_MAX_MS, silenceRetryDelayMs(3))
        assertEquals(SILENCE_RETRY_MAX_MS, silenceRetryDelayMs(50))
    }

    @Test
    fun allZeroIsTrueOnlyForExactZeros() {
        assertTrue(allZero(ShortArray(CAPTURE_SAMPLES)))
        assertFalse(allZero(ShortArray(CAPTURE_SAMPLES).also { it[CAPTURE_SAMPLES - 1] = 1 }))
    }

    @Test
    fun aQuietRoomWithSignalNeverSilencesTheWatch() {
        val watch = SilenceWatch()
        val events = mutableListOf<SilenceEvent>()
        repeat(200) {
            clock += FRAME_MS
            val event = watch.frame(allZero = false, now = clock)
            if (event != SilenceEvent.None) events += event
        }
        assertEquals(emptyList<SilenceEvent>(), events)
    }

    private companion object {
        const val FRAME_MS = 80L
    }
}
