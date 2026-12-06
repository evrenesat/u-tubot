package dev.utubot.phone.update

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class WhatsNewTest {
    private val sha = "a".repeat(64)
    private val history = """
        {"entries":[
          {"versionName":"0.3.9","versionCode":12,"date":"2026-12-06T10:00:00Z","notes_title":"0.3.9 changes","notes":"New: films row\nFixed: cut picker"},
          {"versionName":"0.3.8","versionCode":11,"date":"2026-12-01T10:00:00Z","notes_title":"","notes":""},
          {"versionName":"","versionCode":13,"date":"x","notes":"skipped: no name"},
          {"versionName":"0.4.0","versionCode":-1,"date":"x","notes":"skipped: bad code"},
          "not an object"
        ]}
    """.trimIndent()

    private fun feed(code: Int = 12, notes: String = "", title: String = "") =
        UpdateFeed(code, "0.3.9", "utubot-phone-0.3.9.apk", sha, 10L, notes, title)

    @Test
    fun historyKeepsValidEntriesInOrder() {
        val releases = parsePhoneHistory(history)
        assertEquals(listOf(12, 11), releases.map { it.versionCode })
        assertEquals("0.3.9 changes", releases[0].notesTitle)
        assertEquals("New: films row\nFixed: cut picker", releases[0].notes)
        assertEquals("", releases[1].notes)
    }

    @Test
    fun malformedListReadsAsEmpty() {
        assertTrue(parsePhoneHistory("{not json").isEmpty())
        assertTrue(parsePhoneHistory("[]").isEmpty())
        assertTrue(parsePhoneHistory("""{"entries":"x"}""").isEmpty())
    }

    @Test
    fun historyIsCappedAtTwenty() {
        val many = (1..25).joinToString(",") { """{"versionName":"0.3.$it","versionCode":$it}""" }
        assertEquals(20, parsePhoneHistory("""{"entries":[$many]}""").size)
    }

    @Test
    fun overLongNotesAreLeftOutOfTheHistory() {
        val long = "x".repeat(NOTES_MAX_CHARS + 1)
        val one = parsePhoneHistory("""{"entries":[{"versionName":"0.3.9","versionCode":12,"notes":"$long"}]}""").single()
        assertEquals("", one.notes)
    }

    @Test
    fun installedReleaseIsFoundByCode() {
        val releases = parsePhoneHistory(history)
        assertEquals("0.3.9", installedRelease(releases, 12)?.versionName)
        assertNull(installedRelease(releases, 99))
    }

    @Test
    fun whatIsNewShowsInstalledNotesAndTheNewerOne() {
        val releases = parsePhoneHistory(history)
        val text = whatIsNewText(installedRelease(releases, 11), "0.3.8", feed(12, "New: films row", "0.3.9 changes"), 11)
        assertEquals(
            "Installed: 0.3.8\n\nNo notes for this version.\n\nUpdate available: 0.3.9\n\n0.3.9 changes\nNew: films row",
            text,
        )
    }

    @Test
    fun whatIsNewWithoutAnUpdateShowsOnlyTheInstalledVersion() {
        val text = whatIsNewText(null, "0.3.9", feed(12, "New: films row"), 12)
        assertEquals("Installed: 0.3.9\n\nNo notes for this version.", text)
        assertFalse(text.contains("Update available"))
    }

    @Test
    fun readyTextCarriesTheFirstLineOfTheNotes() {
        assertEquals("Update 0.3.9 ready: New: films row", readyText(feed(notes = "\nNew: films row\nFixed: x")))
        assertEquals("Update 0.3.9 ready (tap Install)", readyText(feed()))
    }

    @Test
    fun feedNotesAreParsedAndLimited() {
        val parsed = parseUpdateFeed(
            """{"package":"dev.utubot.phone","versionCode":12,"versionName":"0.3.9","file":"a.apk","sha256":"$sha","size":5,"notes":"New: a","notes_title":"0.3.9"}""",
        )
        assertEquals("New: a", parsed.notes)
        assertEquals("0.3.9", parsed.notesTitle)
        val tooLong = parseUpdateFeed(
            """{"package":"dev.utubot.phone","versionCode":12,"versionName":"0.3.9","file":"a.apk","sha256":"$sha","size":5,"notes":"${"x".repeat(2001)}"}""",
        )
        assertEquals("", tooLong.notes)
        assertEquals("", parseUpdateFeed(feed().let { """{"package":"dev.utubot.phone","versionCode":12,"versionName":"0.3.9","file":"a.apk","sha256":"$sha","size":5,"notes":7}""" }).notes)
    }

    @Test
    fun firstNoteLineSkipsBlankLines() {
        assertEquals("New: films row", feed(notes = "\n  \nNew: films row\nmore").firstNoteLine())
        assertEquals("", feed().firstNoteLine())
    }

    @Test
    fun savedStatusKeepsTheNotes() {
        val status = UpdateStatus(latest = feed(12, "New: films row", "0.3.9"), state = UpdateState.Ready)
        val restored = statusFromEntries(statusEntries(status, emptyMap()), installed = 11)
        assertEquals("New: films row", restored.latest?.notes)
        assertEquals("0.3.9", restored.latest?.notesTitle)
        assertEquals(UpdateState.Ready, restored.state)
    }

}
