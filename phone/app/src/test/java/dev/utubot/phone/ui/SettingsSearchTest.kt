package dev.utubot.phone.ui

import dev.utubot.phone.voice.ListenScope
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

    @Test
    fun theMicrophoneSourceNamesAndHelpAreInTheIndex() {
        val screen = settingsRows(null, ListenScope.Always)
        val row = screen.single { it.title == "Microphone source (debug build)" }
        assertTrue(row.help.contains("applies the next time listening starts"))
        assertEquals(listOf("Microphone source (debug build)"), SettingsSearch.search(screen, "voice recognition").map { it.title })
        assertEquals(listOf("Microphone source (debug build)"), SettingsSearch.search(screen, "unprocessed").map { it.title })
        assertEquals(listOf("Microphone source (debug build)"), SettingsSearch.search(screen, "automatic gain").map { it.title })
    }

    @Test
    fun theSleepRowsOfTheScreenAreInTheIndex() {
        val screen = settingsRows(null, ListenScope.Always)
        assertTrue(screen.any { it.title == "Sleep when unused" && it.help.contains("without use") })
        assertTrue(screen.any { it.title == "Stay awake while charging" })
        assertEquals(listOf("Sleep when unused"), SettingsSearch.search(screen, "sleep").map { it.title })
        assertEquals(listOf("Stay awake while charging"), SettingsSearch.search(screen, "awake").map { it.title })
        assertTrue(SettingsSearch.search(screen, "charging").any { it.title == "Stay awake while charging" })
    }
}