package dev.utubot.phone.voice

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Test

class RecordingFilterTest {
    private fun recording(sessionId: Int, source: Int) = RecordingInfo(sessionId, source)

    @Test
    fun aRecordingThatFirstAppearsWhileWePlayNeverCountsEvenAfterOurAudioEnds() {
        val filter = RecordingFilter()
        assertEquals(emptyList<Int>(), filter.counting(listOf(recording(40, 1)), playing = true))
        assertEquals(emptyList<Int>(), filter.counting(listOf(recording(40, 1)), playing = false))
    }

    @Test
    fun aRecordingThatFirstAppearsInQuietCounts() {
        val filter = RecordingFilter()
        assertEquals(listOf(41), filter.counting(listOf(recording(41, 1)), playing = false))
        assertEquals(listOf(41), filter.counting(listOf(recording(41, 1)), playing = true))
    }

    @Test
    fun aHotwordSourceNeverCounts() {
        val filter = RecordingFilter()
        assertEquals(emptyList<Int>(), filter.counting(listOf(recording(42, AUDIO_SOURCE_HOTWORD)), playing = false))
    }

    @Test
    fun aVanishedIdIsForgotten() {
        val filter = RecordingFilter()
        assertEquals(emptyList<Int>(), filter.counting(listOf(recording(40, 1)), playing = true))
        assertEquals(emptyList<Int>(), filter.counting(emptyList(), playing = false))
        assertEquals(listOf(40), filter.counting(listOf(recording(40, 1)), playing = false))
    }

    @Test
    fun theRealSamsungSequence() {
        val filter = RecordingFilter()
        val policy = MicPausePolicy(enabled = true)
        val own = setOf(7)
        val ese = recording(60, 1)
        var playing = true
        var now = 0L

        assertEquals(emptyList<Int>(), filter.counting(emptyList(), playing))
        assertEquals(MicPauseAction.None, policy.evaluate(emptyList(), own, now).action)

        now += 1_000
        val appeared = filter.counting(listOf(ese), playing)
        assertEquals(emptyList<Int>(), appeared)
        assertEquals(MicPauseAction.None, policy.evaluate(appeared, own, now).action)

        playing = false
        repeat(30) {
            now += 1_000
            val still = filter.counting(listOf(ese), playing)
            assertEquals(emptyList<Int>(), still)
            assertEquals(MicPauseAction.None, policy.evaluate(still, own, now).action)
        }
        assertFalse(policy.paused)

        val gone = filter.counting(emptyList(), playing)
        assertEquals(emptyList<Int>(), gone)
        assertEquals(MicPauseAction.None, policy.evaluate(gone, own, now).action)
    }
}
