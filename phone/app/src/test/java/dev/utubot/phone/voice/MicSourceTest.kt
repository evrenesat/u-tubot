package dev.utubot.phone.voice

import org.junit.Assert.assertEquals
import org.junit.Test

class MicSourceTest {
    @Test
    fun theDefaultIsVoiceRecognition() {
        assertEquals(MicSource.VoiceRecognition, MicSource.fromParam(null))
        assertEquals(MicSource.VoiceRecognition, MicSource.fromParam("nonsense"))
    }

    @Test
    fun theStoredNameIsRead() {
        assertEquals(MicSource.Mic, MicSource.fromParam("Mic"))
        assertEquals(MicSource.Unprocessed, MicSource.fromParam("Unprocessed"))
    }

    @Test
    fun gainIsClampedToHalfToFourTimes() {
        assertEquals(MIN_INPUT_GAIN, clampInputGain(0.1f), 0f)
        assertEquals(MAX_INPUT_GAIN, clampInputGain(9f), 0f)
        assertEquals(2.5f, clampInputGain(2.5f), 0f)
    }
}
