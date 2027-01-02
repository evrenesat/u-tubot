package dev.utubot.phone.update

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.longOrNull

const val PHONE_PACKAGE = "dev.utubot.phone"

/** The limits of the optional "what is new" notes; the server serves at most this many, each cut to this many characters. */
const val FEED_NOTES_MAX = 8
const val FEED_NOTE_MAX_CHARS = 200
const val NOTES_MAX_CHARS = 2000
const val NOTES_TITLE_MAX_CHARS = 120

private val APK_NAME = Regex("^[A-Za-z0-9._-]{1,128}\\.apk$")
private val SHA256 = Regex("^[0-9a-fA-F]{64}$")

/** The published feed at `/app/phone.json`, validated before the app trusts any field. */
data class UpdateFeed(
    val versionCode: Int,
    val versionName: String,
    val file: String,
    val sha256: String,
    val size: Long,
    val notes: String = "",
    val notesTitle: String = "",
    val changelog: List<String> = emptyList(),
)

/** The first line of the notes, or of the legacy changelog list when the notes are empty: the title the banner and Settings show with the version. */
fun UpdateFeed.firstNoteLine(): String =
    notes.lineSequence().firstOrNull { it.isNotBlank() }?.trim()
        ?: changelog.firstOrNull { it.isNotBlank() }?.trim()
        ?: ""

/** Why a feed was refused; the reason is for the Settings row only. */
class BadFeedException(message: String) : IllegalArgumentException(message)

private val feedJson = Json { ignoreUnknownKeys = true }

/** Parses and validates the feed; throws [BadFeedException] on anything that is not the expected shape. */
fun parseUpdateFeed(text: String): UpdateFeed {
    val obj = runCatching { feedJson.parseToJsonElement(text) as? JsonObject }.getOrNull()
        ?: throw BadFeedException("feed is not a JSON object")
    if (obj.text("package") != PHONE_PACKAGE) throw BadFeedException("feed is for another app")
    val code = obj.number("versionCode")
    if (code == null || code <= 0L || code > Int.MAX_VALUE) throw BadFeedException("feed versionCode is invalid")
    val name = obj.text("versionName")?.takeIf { it.isNotBlank() && it.length <= 64 }
        ?: throw BadFeedException("feed versionName is missing")
    val file = obj.text("file")?.takeIf { APK_NAME.matches(it) } ?: throw BadFeedException("feed file name is refused")
    val sha = obj.text("sha256")?.takeIf { SHA256.matches(it) }?.lowercase()
        ?: throw BadFeedException("feed sha256 is malformed")
    val size = obj.number("size")
    if (size == null || size <= 0L) throw BadFeedException("feed size is invalid")
    val notes = obj.text("notes")?.takeIf { it.length <= NOTES_MAX_CHARS }.orEmpty()
    val notesTitle = obj.text("notes_title")?.takeIf { it.length <= NOTES_TITLE_MAX_CHARS }.orEmpty()
    return UpdateFeed(code.toInt(), name, file, sha, size, notes, notesTitle, obj.changelog())
}

/**
 * The optional "what is new" notes: only the string primitives of the list, trimmed and not blank, an inner newline
 * replaced by a space (the saved status joins the notes with newlines), each cut to [FEED_NOTE_MAX_CHARS] and at most
 * [FEED_NOTES_MAX] of them. A missing or malformed `changelog` is an empty list; it never refuses the feed.
 */
private fun JsonObject.changelog(): List<String> {
    val array = this["changelog"] as? JsonArray ?: return emptyList()
    return array.mapNotNull { entry ->
        val primitive = entry as? JsonPrimitive ?: return@mapNotNull null
        if (!primitive.isString) return@mapNotNull null
        primitive.content.replace("\n", " ").trim().takeIf { it.isNotBlank() }?.take(FEED_NOTE_MAX_CHARS)
    }.take(FEED_NOTES_MAX)
}

private fun JsonObject.primitive(key: String): JsonPrimitive? = this[key] as? JsonPrimitive

private fun JsonObject.text(key: String): String? = primitive(key)?.takeIf { it.isString }?.content

private fun JsonObject.number(key: String): Long? = primitive(key)?.takeUnless { it.isString }?.longOrNull

/** True when the feed names a build newer than the installed one. */
fun isNewer(feed: UpdateFeed, installedCode: Int): Boolean = feed.versionCode > installedCode
