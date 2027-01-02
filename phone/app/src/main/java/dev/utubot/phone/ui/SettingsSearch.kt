package dev.utubot.phone.ui

import dev.utubot.phone.model.SettingsHit
import java.text.Normalizer

/** One row of the Settings screen the search field can return: its section path, title, help text and key. */
data class SettingsRow(val section: String, val title: String, val help: String, val key: String)

/** One search result: the row, the best field that matched (title, path, help or key) and the matched text. */
data class SettingsMatch(val row: SettingsRow, val rank: String, val snippet: String)

/**
 * The Settings screen search, the phone half of the shared settings search (ai/PHONE_SETTINGS_SEARCH_PLAN.md):
 * every word of the query must appear in the title, section path, help text or key of a row. Case and accents don't
 * count, and a word matches inside a longer one ("focus" finds "focused"). A match ranks title over path over help
 * over key, in screen order within a rank. Online the server's ranked index (`GET /v1/settings/index`) decides the
 * rows while its answer is complete; an answer that reaches the server's 50-hit cap falls back to the local ranking
 * so the phone rows never depend on the cap. Offline the same rule runs over the local list.
 */
object SettingsSearch {
    private const val SNIPPET_CHARS = 80
    private const val SERVER_HIT_LIMIT = 50
    private val RANK = listOf("title", "path", "help", "key")

    fun matches(query: String, vararg fields: String): Boolean {
        val words = words(query)
        if (words.isEmpty()) return true
        val haystacks = fields.map(::normalize)
        return words.all { word -> haystacks.any { it.contains(word) } }
    }

    fun search(rows: List<SettingsRow>, query: String): List<SettingsRow> {
        if (words(query).isEmpty()) return rows
        return rank(rows, query).map { it.row }
    }

    fun rank(rows: List<SettingsRow>, query: String): List<SettingsMatch> {
        val queryWords = words(query)
        if (queryWords.isEmpty()) return rows.map { SettingsMatch(it, "", "") }
        val scored = rows.mapIndexedNotNull { index, row ->
            val fields = listOf(row.title, row.section, row.help, row.key)
            val ranks = queryWords.map { word -> fields.indexOfFirst { normalize(it).contains(word) } }
            if (ranks.any { it == -1 }) return@mapIndexedNotNull null
            val best = ranks.min()
            val field = RANK[best]
            val word = queryWords[ranks.indexOf(best)]
            Triple(best to index, field, snippet(fields[best], word))
        }.sortedWith(compareBy({ it.first.first }, { it.first.second }))
        return scored.map { (order, field, snippet) -> SettingsMatch(rows[order.second], field, snippet) }
    }

    /** The server's ranked answer mapped onto the screen's rows: its key order decides the rows, unknown keys stay out. */
    fun fromServer(rows: List<SettingsRow>, hits: List<SettingsHit>): List<SettingsMatch> {
        val byKey = rows.associateBy { it.key }
        return hits.mapNotNull { hit ->
            byKey[hit.key]?.let { row -> SettingsMatch(row, hit.rank.ifEmpty { "server" }, hit.snippet) }
        }
    }

    /** The rows for a query: the complete server hits when online (they answer this query), else the local ranking. */
    fun results(rows: List<SettingsRow>, query: String, hits: List<SettingsHit>?, hitsQuery: String?): List<SettingsMatch> {
        val q = normalizedQuery(query)
        if (q.isEmpty()) return emptyList()
        if (hits != null && hits.size < SERVER_HIT_LIMIT && normalizedQuery(hitsQuery.orEmpty()) == q) {
            return fromServer(rows, hits)
        }
        return rank(rows, query)
    }

    fun words(query: String): List<String> = normalize(query).trim().split(Regex("\\s+")).filter { it.isNotEmpty() }

    fun normalizedQuery(query: String): String = words(query).joinToString(" ")

    fun normalize(text: String): String =
        Normalizer.normalize(text, Normalizer.Form.NFD).replace(Regex("\\p{M}+"), "").lowercase()

    private fun snippet(text: String, word: String): String {
        val folded = normalize(text)
        val at = folded.indexOf(word)
        if (at == -1 || text.length <= SNIPPET_CHARS) return text.take(SNIPPET_CHARS)
        val start = maxOf(0, at - SNIPPET_CHARS / 4)
        return (if (start > 0) "..." else "") + text.substring(start, minOf(text.length, start + SNIPPET_CHARS))
    }
}
