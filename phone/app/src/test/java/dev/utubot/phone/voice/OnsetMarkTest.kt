package dev.utubot.phone.voice

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class OnsetMarkTest {
    @Test
    fun aMarkIsTakenOnceAsTheAgeAndSource() {
        var now = 1_000L
        val mark = OnsetMark { now }
        mark.mark(1_000L, "wake")
        now = 3_400L
        assertEquals(Onset(2_400L, "wake"), mark.take())
        assertNull("it is handed over only once", mark.take())
    }

    @Test
    fun nothingMarkedGivesNull() {
        assertNull(OnsetMark { 5_000L }.take())
    }

    @Test
    fun aMarkOlderThanTenMinutesGivesNull() {
        var now = 1_000L
        val mark = OnsetMark { now }
        mark.mark(1_000L, "tap")
        now = 1_000L + ONSET_MAX_MS + 1
        assertNull(mark.take())
        assertNull("it was dropped, not kept", mark.take())
    }

    @Test
    fun aNegativeAgeGivesNull() {
        val mark = OnsetMark { 500L }
        mark.mark(1_000L, "tap")
        assertNull(mark.take())
    }

    @Test
    fun clearDropsTheMark() {
        val mark = OnsetMark { 3_400L }
        mark.mark(1_000L, "wake")
        mark.clear()
        assertNull(mark.take())
    }
}
