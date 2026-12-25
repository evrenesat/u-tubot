package dev.utubot.phone.ui

import java.text.Normalizer

/** One row of the Settings screen the search field can return: its section, its title and its help text (may be empty). */
data class SettingsRow(val section: String, val title: String, val help: String)

/**
 * The Settings screen search, the phone half of the shared settings search (ai/PHONE_SETTINGS_SEARCH_PLAN.md):
 * every word of the query must appear in the title or the help text of a row. Case and accents don't count, and a
 * word matches inside a longer one ("focus" finds "focused"). The same rule the TV applies in SettingsSearch.java.
 */
object SettingsSearch {
    fun matches(query: String, vararg fields: String): Boolean {
        val words = words(query)
        if (words.isEmpty()) return true
        val haystacks = fields.map(::normalize)
        return words.all { word -> haystacks.any { it.contains(word) } }
    }

    fun search(rows: List<SettingsRow>, query: String): List<SettingsRow> =
        rows.filter { matches(query, it.title, it.help) }

    fun words(query: String): List<String> = normalize(query).split(' ').filter { it.isNotEmpty() }

    fun normalize(text: String): String =
        Normalizer.normalize(text, Normalizer.Form.NFD).replace(Regex("\\p{M}+"), "").lowercase()
}