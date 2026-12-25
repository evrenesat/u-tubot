package dev.utubot.phone.stand

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class StandWindowTest {
    @Test
    fun theConstantsAreTheOnesTheStandNeeds() {
        assertEquals(-1f, BRIGHTNESS_SYSTEM, 0f)
        assertEquals(0.3f, STAND_BRIGHTNESS, 0f)
    }

    @Test
    fun theOffSpecClearsEverything() {
        val spec = windowSpec(standOn = false)
        assertFalse(spec.keepScreenOn)
        assertEquals(BRIGHTNESS_SYSTEM, spec.brightness, 0f)
        assertFalse(spec.immersive)
    }

    @Test
    fun theOnSpecSetsAllThree() {
        val spec = windowSpec(standOn = true)
        assertTrue(spec.keepScreenOn)
        assertEquals(STAND_BRIGHTNESS, spec.brightness, 0f)
        assertTrue(spec.immersive)
    }

    @Test
    fun theErrorSpotWalksTheFourSpotsAndNeverRepeatsOnTheNextCount() {
        val walk = (0..7).map(::standErrorSpot)
        assertEquals(
            listOf(StandSpot.TopStart, StandSpot.BottomEnd, StandSpot.TopEnd, StandSpot.BottomStart),
            walk.take(4),
        )
        assertEquals(walk.take(4), walk.drop(4))
        (0 until 7).forEach { assertNotEquals("failure $it and ${it + 1} share a spot", walk[it], walk[it + 1]) }
    }
}