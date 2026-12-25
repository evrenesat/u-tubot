package dev.utubot.phone.ui

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class SettingsSearchTest {
    private val rows = listOf(
        SettingsRow("Voice", "Wake word", "The wake word listens while the app is running."),
        SettingsRow("Voice", "Release the microphone when another app records",
            "Lets keyboard dictation, calls and other recorders use the microphone; listening resumes by itself."),
        SettingsRow("Voice", "Longest recording", ""),
        SettingsRow("Theme", "Theme", ""),
    )

    @Test
    fun emptyQueryMatchesEveryRow() {
        assertTrue(SettingsSearch.matches("", "Wake word"))
        assertEquals(rows, SettingsSearch.search(rows, "  "))
    }

    @Test
    fun titleMatchesIgnoreCase() {
        assertEquals(listOf(rows[0]), SettingsSearch.search(rows, "WAKE word"))
    }

    @Test
    fun aPhraseOnlyInTheHelpTextFindsItsRow() {
        assertEquals(listOf(rows[1]), SettingsSearch.search(rows, "dictation"))
        assertEquals(listOf(rows[1]), SettingsSearch.search(rows, "resumes by itself"))
    }

    @Test
    fun aWordMatchesInsideALongerOne() {
        assertEquals(listOf(rows[2]), SettingsSearch.search(rows, "ecording"))
        assertEquals(listOf(rows[1]), SettingsSearch.search(rows, "dictatio"))
    }

    @Test
    fun everyWordMustMatch() {
        assertTrue(SettingsSearch.search(rows, "dictation microphone").isNotEmpty())
        assertTrue(SettingsSearch.search(rows, "dictation theme").isEmpty())
        assertFalse(SettingsSearch.matches("theme wake", "Wake word", ""))
    }

    @Test
    fun accentsDoNotCount() {
        assertEquals("emission", SettingsSearch.normalize("Émission"))
        assertTrue(SettingsSearch.matches("EMISSION", "an emission test"))
    }
}