package dev.utubot.phone.voice

import org.junit.Assert.assertEquals
import org.junit.Test

class CourtesyTest {
    @Test
    fun theMicrophoneReleasesOnlyWhenNoOneNeedsIt() {
        val cases = listOf(
            listOf(true, true, true) to true,
            listOf(false, false, false) to true,
            listOf(false, true, true) to false,
            listOf(false, false, true) to false,
            listOf(true, false, false) to true,
        )
        for ((input, expected) in cases) {
            assertEquals("inCall=${input[0]} screenOn=${input[1]} wake=${input[2]}", expected, releaseForCourtesy(input[0], input[1], input[2]))
        }
    }
}
