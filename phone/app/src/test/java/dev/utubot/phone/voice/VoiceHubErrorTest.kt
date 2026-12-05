package dev.utubot.phone.voice

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNull
import org.junit.Test

class VoiceHubErrorTest {
    @Test
    fun aSecondIdenticalErrorGetsANewIdSoThePageShowsItAgain() {
        VoiceHub.fail("Microphone released. Recording did not start.")
        val first = VoiceHub.error.value
        VoiceHub.fail(null)
        assertNull(VoiceHub.error.value)
        VoiceHub.fail("Microphone released. Recording did not start.")
        val second = VoiceHub.error.value
        assertEquals("Microphone released. Recording did not start.", second?.message)
        assertNotEquals("the second error has its own id", first?.id, second?.id)
    }

    @Test
    fun aRepeatedRetryMessageGetsANewId() {
        VoiceHub.fail("Microphone in use by another app. Retrying in 10 s.")
        val first = VoiceHub.error.value
        VoiceHub.fail("Microphone in use by another app. Retrying in 10 s.")
        val second = VoiceHub.error.value
        assertNotEquals(first?.id, second?.id)
    }
}
