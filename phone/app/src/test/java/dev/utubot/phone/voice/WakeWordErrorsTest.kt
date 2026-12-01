package dev.utubot.phone.voice

import ai.picovoice.porcupine.PorcupineActivationException
import ai.picovoice.porcupine.PorcupineActivationLimitException
import ai.picovoice.porcupine.PorcupineActivationRefusedException
import ai.picovoice.porcupine.PorcupineActivationThrottledException
import ai.picovoice.porcupine.PorcupineInvalidArgumentException
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class WakeWordErrorsTest {
    private val refused = "Picovoice refused this key (device limit reached or key reset). Check your Picovoice Console, then enter the key again in Settings."

    @Test
    fun typedExceptionsGetPlainText() {
        assertEquals(refused, wakeWordErrorText(PorcupineActivationRefusedException("x")))
        assertEquals(refused, wakeWordErrorText(PorcupineActivationLimitException("x")))
        assertEquals("Picovoice is throttling this key; try again later.", wakeWordErrorText(PorcupineActivationThrottledException("x")))
        assertEquals("Picovoice could not activate this key (offline?).", wakeWordErrorText(PorcupineActivationException("x")))
        assertEquals("The wake word key looks invalid.", wakeWordErrorText(PorcupineInvalidArgumentException("x")))
    }

    @Test
    fun otherErrorsShowClassAndMessage() {
        assertEquals("IllegalStateException: boom", wakeWordErrorText(IllegalStateException("boom")))
        assertTrue(wakeWordErrorText(RuntimeException()).startsWith("RuntimeException"))
    }
}
