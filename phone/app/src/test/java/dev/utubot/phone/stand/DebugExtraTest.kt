package dev.utubot.phone.stand

import dev.utubot.phone.CRASH_RENDERER_EXTRA
import dev.utubot.phone.STAND_EXTRA
import dev.utubot.phone.debugExtraAllowed
import dev.utubot.phone.debugExtraOn
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

/** The rules of the stand soak's debug extras: a debug build acts on them, a release build never does, and the soak and the app agree on the wire — String extras carrying the word "true". */
class DebugExtraTest {
    @Test
    fun aDebugBuildActsWithTheExtraPresent() {
        assertTrue(debugExtraAllowed(debug = true, present = true))
    }

    @Test
    fun aReleaseBuildIgnoresTheExtraPresent() {
        assertFalse(debugExtraAllowed(debug = false, present = true))
    }

    @Test
    fun noExtraActsInEitherBuild() {
        assertFalse(debugExtraAllowed(debug = true, present = false))
        assertFalse(debugExtraAllowed(debug = false, present = false))
    }

    @Test
    fun theSoakSendsTheTwoNamesTheAppReads() {
        assertEquals("stand", STAND_EXTRA)
        assertEquals("crash_renderer", CRASH_RENDERER_EXTRA)
    }

    @Test
    fun theExtraActsOnlyOnTheWordTrue() {
        assertTrue(debugExtraOn("true"))
        assertFalse(debugExtraOn("false"))
        assertFalse(debugExtraOn("True"))
        assertFalse(debugExtraOn(null))
    }

    @Test
    fun theSoakSendsTheTwoStringExtrasTheAppReads() {
        val script = soakScript().readText()
        assertTrue("the soak sends the stand extra as a String extra (--es stand true)", script.contains("--es $STAND_EXTRA true"))
        assertTrue("the soak sends the crash extra as a String extra (--es crash_renderer true)", script.contains("--es $CRASH_RENDERER_EXTRA true"))
    }

    /** The soak script, found by walking up from the module directory the test runs in. */
    private fun soakScript(): File {
        var dir: File? = File(System.getProperty("user.dir").orEmpty()).absoluteFile
        while (dir != null) {
            val script = File(dir, "scripts/stand-soak.sh")
            if (script.isFile) return script
            dir = dir.parentFile
        }
        error("phone/scripts/stand-soak.sh not found from ${System.getProperty("user.dir")}")
    }
}
