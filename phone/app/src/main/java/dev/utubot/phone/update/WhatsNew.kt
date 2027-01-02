package dev.utubot.phone.update

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.longOrNull
import java.util.Locale

/** One release of the phone changelog at `/app/phone-changelog.json`: the name, the code, the date and the plain notes. */
data class PhoneRelease(
    val versionName: String,
    val versionCode: Int,
    val date: String,
    val notesTitle: String,
    val notes: String,
)

/** The most entries the phone keeps from the server's list (the server sends at most 20). */
const val WHATS_NEW_MAX_ENTRIES = 20

/** The resource strings of the "What is new" text; templates carry `%1$s` for the version name. */
data class WhatsNewStrings(
    val installed: String,
    val updateAvailable: String,
    val noNotes: String,
)

private val historyJson = Json { ignoreUnknownKeys = true }

/** Parses the changelog list; a malformed entry is skipped, a malformed list reads as empty. */
fun parsePhoneHistory(text: String): List<PhoneRelease> {
    val root = runCatching { historyJson.parseToJsonElement(text) as? JsonObject }.getOrNull() ?: return emptyList()
    val entries = (root["entries"] as? JsonArray).orEmpty()
    return entries.mapNotNull { element ->
        val obj = element as? JsonObject ?: return@mapNotNull null
        val name = text(obj, "versionName")?.takeIf { it.isNotBlank() && it.length <= 64 } ?: return@mapNotNull null
        val code = number(obj, "versionCode")?.takeIf { it in 1..Int.MAX_VALUE }?.toInt() ?: return@mapNotNull null
        PhoneRelease(
            versionName = name,
            versionCode = code,
            date = text(obj, "date").orEmpty(),
            notesTitle = text(obj, "notes_title")?.takeIf { it.length <= NOTES_TITLE_MAX_CHARS }.orEmpty(),
            notes = text(obj, "notes")?.takeIf { it.length <= NOTES_MAX_CHARS }.orEmpty(),
        )
    }.take(WHATS_NEW_MAX_ENTRIES)
}

/**
 * The notes of the installed build: from the server's history when it lists it, otherwise from the stored latest
 * feed when that feed is the installed build; null when neither names it.
 */
fun installedRelease(
    releases: List<PhoneRelease>,
    installedCode: Int,
    latest: UpdateFeed? = null,
): PhoneRelease? =
    releases.firstOrNull { it.versionCode == installedCode }
        ?: latest?.takeIf { it.versionCode == installedCode }?.let { feed ->
            PhoneRelease(
                versionName = feed.versionName,
                versionCode = feed.versionCode,
                date = "",
                notesTitle = feed.notesTitle,
                notes = feed.notes.trim().ifEmpty { feed.changelog.joinToString("\n").trim() },
            )
        }

/**
 * The text of "What is new": the installed build's notes, then the newer build's notes when an update is known.
 * Plain text, one block per release; a release without notes says so.
 */
fun whatIsNewText(
    installed: PhoneRelease?,
    installedName: String,
    latest: UpdateFeed?,
    installedCode: Int,
    strings: WhatsNewStrings,
): String {
    val blocks = mutableListOf<String>()
    blocks += String.format(Locale.ROOT, strings.installed, installedName) +
        releaseNotesBlock(installed?.notes.orEmpty(), installed?.notesTitle.orEmpty(), strings.noNotes)
    if (latest != null && isNewer(latest, installedCode)) {
        val notes = latest.notes.trim().ifEmpty { latest.changelog.joinToString("\n").trim() }
        blocks += String.format(Locale.ROOT, strings.updateAvailable, latest.versionName) +
            releaseNotesBlock(notes, latest.notesTitle, strings.noNotes)
    }
    return blocks.joinToString("\n\n")
}

private fun releaseNotesBlock(notes: String, title: String, noNotes: String): String {
    val body = notes.trim()
    if (body.isEmpty()) return "\n\n$noNotes"
    val heading = title.trim().takeIf { it.isNotEmpty() && it != body.lineSequence().first().trim() }
    return if (heading == null) "\n\n$body" else "\n\n$heading\n$body"
}

private fun text(obj: JsonObject, key: String): String? = (obj[key] as? JsonPrimitive)?.takeIf { it.isString }?.content

private fun number(obj: JsonObject, key: String): Long? = (obj[key] as? JsonPrimitive)?.takeUnless { it.isString }?.longOrNull
