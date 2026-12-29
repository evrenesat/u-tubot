package dev.utubot.phone.voice

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.IOException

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
    fun theInjectedFileSourceIsRejectedInANonDebuggableBuild() {
        assertEquals(MicSource.VoiceRecognition, MicSource.fromParam("Injected", debuggable = false))
        assertEquals(MicSource.Injected, MicSource.fromParam("Injected", debuggable = true))
    }

    @Test
    fun aRefusedSourceFallsBackToVoiceRecognition() {
        assertEquals(MicSource.VoiceRecognition, honouredSource(MicSource.Unprocessed) { it != MicSource.Unprocessed })
        assertEquals(MicSource.Mic, honouredSource(MicSource.Mic) { true })
    }

    @Test
    fun voiceRecognitionRefusedFailsTheCapture() {
        assertThrows(IOException::class.java) { honouredSource(MicSource.VoiceRecognition) { false } }
        assertThrows(IOException::class.java) { honouredSource(MicSource.Unprocessed) { false } }
    }

    @Test
    fun everySourceHasAShortDistinctHelp() {
        val helps = MicSource.entries.map { it.help }
        helps.forEach { help ->
            assertTrue(help.isNotBlank())
            assertTrue(help.length <= 100)
        }
        assertEquals(helps.size, helps.distinct().size)
    }

    @Test
    fun theGainHintDoesNotPromiseAFix() {
        assertFalse(INPUT_GAIN_HINT.contains("Raise it"))
    }

    @Test
    fun gainIsClampedToHalfToFourTimes() {
        assertEquals(MIN_INPUT_GAIN, clampInputGain(0.1f), 0f)
        assertEquals(MAX_INPUT_GAIN, clampInputGain(9f), 0f)
        assertEquals(2.5f, clampInputGain(2.5f), 0f)
    }
}
