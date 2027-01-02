package dev.utubot.phone.ui

import dev.utubot.phone.model.SettingsHit
import dev.utubot.phone.voice.ListenScope
import dev.utubot.phone.voice.MicStatus
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

class SettingsSearchTest {
    private val rows = listOf(
        SettingsRow("Voice", "Wake word", "The wake word listens while the app is running.", "phone.wake_word_enabled"),
        SettingsRow("Voice", "Release the microphone when another app records",
            "Lets keyboard dictation, calls and other recorders use the microphone; listening resumes by itself.",
            "phone.release_mic_for_other_apps"),
        SettingsRow("Voice", "Longest recording", "", "phone.max_record_s"),
        SettingsRow("Theme", "Theme", "", "phone.theme_mode"),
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
    fun aSectionPathMatchFindsItsRows() {
        assertEquals(listOf(rows[3]), SettingsSearch.search(rows, "Theme"))
        assertEquals(listOf(rows[0], rows[1], rows[2]), SettingsSearch.search(rows, "voice"))
        assertEquals(listOf(rows[3]), SettingsSearch.search(rows, "theme"))
    }

    @Test
    fun aKeyMatchFindsItsRow() {
        assertEquals(listOf(rows[3]), SettingsSearch.search(rows, "theme_mode"))
        assertEquals(listOf(rows[0]), SettingsSearch.search(rows, "wake_word_enabled"))
        assertEquals(listOf(rows[1]), SettingsSearch.search(rows, "release_mic"))
    }

    @Test
    fun titleRanksOverPathOverHelpOverKey() {
        val crafted = listOf(
            SettingsRow("Other", "Other", "Other", "x.voice_flag"),
            SettingsRow("Other", "Other", "Holds a voice note", "x.plain"),
            SettingsRow("Voice section", "Other", "Other", "x.plain2"),
            SettingsRow("Other", "Voice setting", "Other", "x.plain3"),
        )
        assertEquals(
            listOf(crafted[3], crafted[2], crafted[1], crafted[0]),
            SettingsSearch.search(crafted, "voice"),
        )
        val ranked = SettingsSearch.rank(crafted, "voice")
        assertEquals(listOf("title", "path", "help", "key"), ranked.map { it.rank })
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
        val accentRow = listOf(SettingsRow("Café", "Naïve mode", "Un problème", "x.cafe"))
        assertEquals(listOf(accentRow[0]), SettingsSearch.search(accentRow, "cafe"))
        assertEquals(listOf(accentRow[0]), SettingsSearch.search(accentRow, "probleme"))
    }

    @Test
    fun theServerAnswerDecidesRowsAndOrderWhenItAnswersTheQuery() {
        val hits = listOf(
            SettingsHit("phone.theme_mode", "Theme", "Theme", "", "title", "Theme"),
            SettingsHit("phone.wake_word_enabled", "Wake word", "Voice", "", "path", "Voice"),
            SettingsHit("x.unknown", "Other", "Other", "", "title", "Other"),
        )
        val matches = SettingsSearch.results(rows, "theme wake", hits, "theme wake")
        assertEquals(listOf(rows[3], rows[0]), matches.map { it.row })
        assertEquals(listOf("title", "path"), matches.map { it.rank })
        assertEquals(listOf("Theme", "Voice"), matches.map { it.snippet })
        // A server answer for another query is not used; the local ranking answers.
        assertEquals(listOf(rows[3]), SettingsSearch.results(rows, "theme", hits, "voice").map { it.row })
        assertEquals(listOf(rows[3]), SettingsSearch.results(rows, "theme", null, null).map { it.row })
    }

    @Test
    fun theMicrophoneSourceNamesAndHelpAreInTheIndex() {
        val screen = settingsRows(ListenScope.Always)
        val row = screen.single { it.title == "Microphone source (debug build)" }
        assertTrue(row.help.contains("applies the next time listening starts"))
        assertEquals(listOf("Microphone source (debug build)"), SettingsSearch.search(screen, "voice recognition").map { it.title })
        assertEquals(listOf("Microphone source (debug build)"), SettingsSearch.search(screen, "unprocessed").map { it.title })
        assertEquals(listOf("Microphone source (debug build)"), SettingsSearch.search(screen, "automatic gain").map { it.title })
        assertEquals(listOf("Microphone source (debug build)"), SettingsSearch.search(screen, "mic_source").map { it.title })
    }

    @Test
    fun theMicrophoneSourceOptionHelpPhrasesAreSearchable() {
        val screen = settingsRows(ListenScope.Always)
        val row = screen.single { it.title == "Microphone source (debug build)" }
        val phrases = listOf(
            "The default and the best choice.",
            "Many phones add automatic gain here, so the level changes.",
            "Raw sound with no gain or noise handling: quiet and noisy. Not on every phone.",
            "Test builds only: plays a file instead of the microphone.",
        )
        for (phrase in phrases) {
            assertTrue("the microphone source row misses \"$phrase\"", row.help.contains(phrase))
            assertEquals(
                listOf("Microphone source (debug build)"),
                SettingsSearch.search(screen, phrase).map { it.title },
            )
        }
        for (query in listOf("best choice", "many phones", "level changes", "not on every phone", "plays a file")) {
            assertEquals(
                listOf("Microphone source (debug build)"),
                SettingsSearch.search(screen, query).map { it.title },
            )
        }
    }

    @Test
    fun theSleepRowsOfTheScreenAreInTheIndex() {
        val screen = settingsRows(ListenScope.Always)
        assertTrue(screen.any { it.title == "Sleep when unused" && it.help.contains("without use") })
        assertTrue(screen.any { it.title == "Stay awake while charging" })
        assertEquals(
            listOf("Sleep when unused", "Stay awake while charging"),
            SettingsSearch.search(screen, "sleep").map { it.title },
        )
        assertEquals(listOf("Stay awake while charging"), SettingsSearch.search(screen, "awake").map { it.title })
        assertTrue(SettingsSearch.search(screen, "charging").any { it.title == "Stay awake while charging" })
    }

    @Test
    fun everyScreenRowHasAUniquePhoneKeyAndTheSectionsAreSearchable() {
        val screen = settingsRows(ListenScope.Always)
        assertEquals(screen.size, screen.map { it.key }.distinct().size)
        assertTrue(screen.all { it.key.startsWith("phone.") })
        assertEquals(listOf("Theme"), SettingsSearch.search(screen, "Theme").map { it.title })
        assertEquals(listOf("Server"), SettingsSearch.search(screen, "phone.server").map { it.title })
        assertEquals(listOf("Switch to stand when charging"), SettingsSearch.search(screen, "stand_on_charger").map { it.title })
        assertTrue(SettingsSearch.search(screen, "Voice").all { it.section == "Voice" })
    }

    @Test
    fun everyPhoneRowHelpWordIsInTheServerIndex() {
        var dir: File? = File(System.getProperty("user.dir").orEmpty()).absoluteFile
        while (dir != null && !File(dir, "ai/settings/schema.json").isFile) dir = dir.parentFile
        val root = dir ?: error("ai/settings/schema.json not found from ${System.getProperty("user.dir")}")
        val doc = Json.parseToJsonElement(File(root, "ai/settings/schema.json").readText()).jsonObject
        val groups = doc["groups"]!!.jsonArray.associate {
            it.jsonObject["id"]!!.jsonPrimitive.content to it.jsonObject["title"]!!.jsonPrimitive.content
        }
        val entries = doc["settings"]!!.jsonArray.map { it.jsonObject }
            .filter { s -> s["clients"]!!.jsonArray.any { it.jsonPrimitive.content == "phone" } }
            .associateBy { it["key"]!!.jsonPrimitive.content }
        for (scope in ListenScope.entries) {
            for (row in settingsRows(scope)) {
                val setting = entries[row.key] ?: error("the server index has no ${row.key}")
                assertEquals(groups[setting["group"]!!.jsonPrimitive.content], row.section)
                val helpField = setting["help"]
                val serverHelp = SettingsSearch.normalize(
                    setting["description"]!!.jsonPrimitive.content + " " +
                        (if (helpField != null) helpField.jsonPrimitive.content else ""),
                )
                for (word in SettingsSearch.words(row.help)) {
                    assertTrue("${row.key}: the server index misses \"$word\"", serverHelp.contains(word))
                }
                for (word in SettingsSearch.words(serverHelp)) {
                    assertTrue("${row.key}: the phone row misses \"$word\"", SettingsSearch.normalize(row.help).contains(word))
                }
            }
        }
    }

    private fun schemaServerRows(): List<SettingsRow> {
        var dir: File? = File(System.getProperty("user.dir").orEmpty()).absoluteFile
        while (dir != null && !File(dir, "ai/settings/schema.json").isFile) dir = dir.parentFile
        val root = dir ?: error("ai/settings/schema.json not found from ${System.getProperty("user.dir")}")
        val doc = Json.parseToJsonElement(File(root, "ai/settings/schema.json").readText()).jsonObject
        val groups = doc["groups"]!!.jsonArray.associate {
            it.jsonObject["id"]!!.jsonPrimitive.content to it.jsonObject["title"]!!.jsonPrimitive.content
        }
        return doc["settings"]!!.jsonArray.map { it.jsonObject }
            .filter { s -> s["clients"]!!.jsonArray.any { it.jsonPrimitive.content == "phone" } }
            .map { s ->
                val description = s["description"]!!.jsonPrimitive.content
                val help = s["help"]?.jsonPrimitive?.content.orEmpty()
                SettingsRow(
                    groups[s["group"]!!.jsonPrimitive.content]!!,
                    s["title"]!!.jsonPrimitive.content,
                    (description + " " + help).trim(),
                    s["key"]!!.jsonPrimitive.content,
                )
            }
    }

    @Test
    fun onlineAndOfflineSearchReturnTheSameRowsForEveryScopeAndPhrase() {
        val serverRows = schemaServerRows()
        val queries = listOf(
            "running", "on screen", "runs", "only", "hey jarvis", "wake word", "quiet voices", "copes",
            "a", "e", "s", "t", "d",
        )
        for (scope in ListenScope.entries) {
            val localRows = settingsRows(scope)
            val wake = localRows.single { it.key == "phone.wake_word_enabled" }
            assertEquals("Wake word", wake.title)
            assertTrue(wake.help.contains("The wake word listens while the app is running"))
            assertTrue(wake.help.contains("The wake word listens while the app is on screen"))
            for (query in queries) {
                assertEquals(
                    "online and offline differ for \"$query\" at $scope",
                    SettingsSearch.search(serverRows, query).map { it.key },
                    SettingsSearch.search(localRows, query).map { it.key },
                )
            }
            for (query in listOf("running", "on screen", "hey jarvis", "wake word", "a", "s")) {
                assertEquals(
                    "online and offline ranks differ for \"$query\" at $scope",
                    SettingsSearch.rank(serverRows, query).map { it.row.key to it.rank },
                    SettingsSearch.rank(localRows, query).map { it.row.key to it.rank },
                )
            }
        }
    }

    @Test
    fun aCappedServerAnswerFallsBackToTheLocalRankingForBroadQueries() {
        val screen = settingsRows(ListenScope.Always)
        val capped = (1..50).map {
            SettingsHit("x.schema_$it", "Other", "Other", "", "title", "Other")
        }
        val matches = SettingsSearch.results(screen, "a", capped, "a")
        assertEquals(SettingsSearch.rank(screen, "a"), matches)
        assertTrue(matches.size > 9)
        assertEquals(matches.size, matches.map { it.row.key }.distinct().size)
        assertTrue(matches.any { it.row.key == "phone.theme_mode" })
    }

    @Test
    fun theMicSourceRowHelpMatchesTheSchemaTextSoOnlineAndOfflineSnippetsAgree() {
        val serverRows = schemaServerRows()
        val localRows = settingsRows(ListenScope.Always)
        val server = serverRows.single { it.key == "phone.mic_source" }
        val local = localRows.single { it.key == "phone.mic_source" }
        assertEquals(server.help, local.help)
        for (query in listOf("best choice", "many phones", "level changes", "not on every phone", "plays a file")) {
            val online = SettingsSearch.rank(serverRows, query).single { it.row.key == "phone.mic_source" }
            val offline = SettingsSearch.rank(localRows, query).single { it.row.key == "phone.mic_source" }
            assertEquals(online.rank, offline.rank)
            assertEquals(online.snippet, offline.snippet)
        }
    }

    @Test
    fun theInputGainRowHelpMatchesTheSchemaTextSoOnlineAndOfflineSnippetsAgree() {
        val serverRows = schemaServerRows()
        val localRows = settingsRows(ListenScope.Always)
        val server = serverRows.single { it.key == "phone.input_gain" }
        val local = localRows.single { it.key == "phone.input_gain" }
        assertEquals(server.help, local.help)
        for (query in listOf("1.0x", "diagnostics line", "quiet voices", "scales the sound")) {
            val online = SettingsSearch.rank(serverRows, query).single { it.row.key == "phone.input_gain" }
            val offline = SettingsSearch.rank(localRows, query).single { it.row.key == "phone.input_gain" }
            assertEquals(online.rank, offline.rank)
            assertEquals(online.snippet, offline.snippet)
        }
    }

    @Test
    fun everyRowKeyHasItsOwnHighlightBlock() {
        var dir: File? = File(System.getProperty("user.dir").orEmpty()).absoluteFile
        while (dir != null && !File(dir, "ai/settings/schema.json").isFile) dir = dir.parentFile
        val root = dir ?: error("the repository root is not found from ${System.getProperty("user.dir")}")
        val source = File(root, "phone/app/src/main/java/dev/utubot/phone/ui/SettingsScreen.kt").readText()
        for (key in settingsRows(ListenScope.Always).map { it.key }) {
            assertTrue("$key has no SettingGroup block for the jump and highlight", source.contains("SettingGroup(\"$key\", highlightKey, requesters)"))
        }
        for (key in listOf("phone.pause_listening", "phone.sensitivity", "phone.input_gain", "phone.mic_source")) {
            assertTrue("$key does not show its hidden-state note", source.contains("hiddenSettingNote(\"$key\""))
        }
    }

    @Test
    fun hiddenSettingsStillHaveANoteForTheJumpAndHighlight() {
        val keys = settingsRows(ListenScope.Always).map { it.key }
        assertEquals(18, keys.size)
        assertEquals("Microphone source is shown only in debug builds.", hiddenSettingNote("phone.mic_source", true, MicStatus.Listening, false))
        assertNull(hiddenSettingNote("phone.mic_source", true, MicStatus.Listening, true))
        assertEquals("Turn on the wake word to change sensitivity.", hiddenSettingNote("phone.sensitivity", false, MicStatus.Listening, true))
        assertNull(hiddenSettingNote("phone.sensitivity", true, MicStatus.Listening, true))
        assertEquals("Turn on the wake word to change input gain.", hiddenSettingNote("phone.input_gain", false, MicStatus.Listening, true))
        assertNull(hiddenSettingNote("phone.input_gain", true, MicStatus.Listening, true))
        assertEquals("Wake up the microphone to pause listening.", hiddenSettingNote("phone.pause_listening", true, MicStatus.Asleep, true))
        assertEquals("Turn on listening to pause it for ten minutes.", hiddenSettingNote("phone.pause_listening", true, MicStatus.Off, true))
        assertNull(hiddenSettingNote("phone.pause_listening", true, MicStatus.Listening, true))
        for (key in keys) {
            for (wake in listOf(true, false)) {
                for (mic in MicStatus.entries) {
                    for (debug in listOf(true, false)) {
                        val note = hiddenSettingNote(key, wake, mic, debug)
                        assertTrue(note == null || note.isNotEmpty())
                    }
                }
            }
        }
    }
}
