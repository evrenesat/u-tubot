package dev.utubot.phone.ui

import org.junit.Assert.assertEquals
import org.junit.Test

class RouteTest {
    @Test
    fun everyInputCombinationHasOneScreen() {
        assertEquals(Route.Loading, routeOf(loaded = false, paired = false, settingsOpen = false, standOn = false))
        assertEquals(Route.Loading, routeOf(loaded = false, paired = false, settingsOpen = false, standOn = true))
        assertEquals(Route.Loading, routeOf(loaded = false, paired = false, settingsOpen = true, standOn = false))
        assertEquals(Route.Loading, routeOf(loaded = false, paired = false, settingsOpen = true, standOn = true))
        assertEquals(Route.Loading, routeOf(loaded = false, paired = true, settingsOpen = false, standOn = false))
        assertEquals(Route.Loading, routeOf(loaded = false, paired = true, settingsOpen = false, standOn = true))
        assertEquals(Route.Loading, routeOf(loaded = false, paired = true, settingsOpen = true, standOn = false))
        assertEquals(Route.Loading, routeOf(loaded = false, paired = true, settingsOpen = true, standOn = true))
        assertEquals(Route.Pair, routeOf(loaded = true, paired = false, settingsOpen = false, standOn = false))
        assertEquals(Route.Pair, routeOf(loaded = true, paired = false, settingsOpen = false, standOn = true))
        assertEquals(Route.Pair, routeOf(loaded = true, paired = false, settingsOpen = true, standOn = false))
        assertEquals(Route.Pair, routeOf(loaded = true, paired = false, settingsOpen = true, standOn = true))
        assertEquals(Route.Stand, routeOf(loaded = true, paired = true, settingsOpen = false, standOn = true))
        assertEquals(Route.Stand, routeOf(loaded = true, paired = true, settingsOpen = true, standOn = true))
        assertEquals(Route.Settings, routeOf(loaded = true, paired = true, settingsOpen = true, standOn = false))
        assertEquals(Route.Shell, routeOf(loaded = true, paired = true, settingsOpen = false, standOn = false))
    }

    @Test
    fun chromeIsVisibleOnTheShellOnly() {
        Route.entries.forEach { route ->
            assertEquals(route == Route.Shell, chromeVisible(route))
        }
    }
}