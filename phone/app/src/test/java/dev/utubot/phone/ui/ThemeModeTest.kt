package dev.utubot.phone.ui

import androidx.appcompat.app.AppCompatDelegate
import dev.utubot.phone.net.UtubotApi
import dev.utubot.phone.shell.phoneUrl
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class ThemeModeTest {
    private val server = UtubotApi.parseBaseUrl("u.example.com")!!

    @Test
    fun modeMapsToQueryValue() {
        assertEquals("https://u.example.com/phone/?theme=auto&spoken=medium", phoneUrl(server, ThemeMode.Auto).toString())
        assertEquals("https://u.example.com/phone/?theme=light&spoken=medium", phoneUrl(server, ThemeMode.Day).toString())
        assertEquals("https://u.example.com/phone/?theme=dark&spoken=medium", phoneUrl(server, ThemeMode.Night).toString())
    }

    @Test
    fun modeMapsToNightMode() {
        assertEquals(AppCompatDelegate.MODE_NIGHT_FOLLOW_SYSTEM, ThemeMode.Auto.nightMode)
        assertEquals(AppCompatDelegate.MODE_NIGHT_NO, ThemeMode.Day.nightMode)
        assertEquals(AppCompatDelegate.MODE_NIGHT_YES, ThemeMode.Night.nightMode)
    }

    @Test
    fun storedValueParsesWithAutoDefault() {
        assertEquals(ThemeMode.Auto, ThemeMode.fromParam(null))
        assertEquals(ThemeMode.Auto, ThemeMode.fromParam("junk"))
        assertEquals(ThemeMode.Night, ThemeMode.fromParam("dark"))
        assertEquals(ThemeMode.Day, ThemeMode.fromParam("light"))
    }

    @Test
    fun pullToRefreshOnlyAtTop() {
        assertFalse(childCanScrollUp(false))
        assertTrue(childCanScrollUp(true))
    }
}
