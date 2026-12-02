package dev.utubot.phone.voice

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class WakeWordErrorsTest {
    @Test
    fun aFailedModelLoadSaysSoAndThatPushToTalkStillWorks() {
        assertEquals(
            "The wake word model could not load (IllegalStateException: boom). Push to talk still works.",
            wakeWordErrorText(IllegalStateException("boom")),
        )
    }

    @Test
    fun anErrorWithoutAMessageShowsItsClass() {
        val text = wakeWordErrorText(RuntimeException())
        assertTrue(text, text.startsWith("The wake word model could not load (RuntimeException)"))
    }
}
