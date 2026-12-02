package dev.utubot.phone.voice

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class PlaybackGateTest {
    @Test
    fun tellsOnlyWhenTheFirstSourceStartsAndTheLastStops() {
        val told = mutableListOf<Boolean>()
        val gate = PlaybackGate { told += it }
        gate.start(PlaybackGate.PAGE)
        gate.start(PlaybackGate.PAGE)
        gate.start(PlaybackGate.TTS)
        gate.end(PlaybackGate.PAGE)
        assertTrue(gate.playing())
        assertEquals(listOf(true), told)
        gate.end(PlaybackGate.TTS)
        gate.end(PlaybackGate.TTS)
        assertFalse(gate.playing())
        assertEquals(listOf(true, false), told)
    }

    @Test
    fun resetForgetsWhatAClosedPageWasPlaying() {
        val told = mutableListOf<Boolean>()
        val gate = PlaybackGate { told += it }
        gate.start(PlaybackGate.PAGE)
        gate.reset()
        gate.reset()
        assertEquals(listOf(true, false), told)
    }
}
