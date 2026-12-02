package dev.utubot.phone.ui

import androidx.appcompat.app.AppCompatDelegate

enum class ThemeMode(val param: String, val label: String, val nightMode: Int) {
    Auto("auto", "Auto (follow system)", AppCompatDelegate.MODE_NIGHT_FOLLOW_SYSTEM),
    Day("light", "Day", AppCompatDelegate.MODE_NIGHT_NO),
    Night("dark", "Night", AppCompatDelegate.MODE_NIGHT_YES);

    companion object {
        fun fromParam(value: String?): ThemeMode = entries.firstOrNull { it.param == value } ?: Auto
    }
}

/** Pull-to-refresh may only start when the page is scrolled to its top. */
fun childCanScrollUp(webViewCanScrollUp: Boolean): Boolean = webViewCanScrollUp
