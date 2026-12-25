package dev.utubot.phone.ui

/** The one screen the app draws: nothing while it reads the pairing, then pairing, the page, Settings over it, or the stand. */
enum class Route { Loading, Pair, Shell, Settings, Stand }

fun routeOf(loaded: Boolean, paired: Boolean, settingsOpen: Boolean, standOn: Boolean): Route = when {
    !loaded -> Route.Loading
    !paired -> Route.Pair
    standOn -> Route.Stand
    settingsOpen -> Route.Settings
    else -> Route.Shell
}

/** The microphone chip, the gear and the update banner belong to the page alone; the stand and Settings hide them. */
fun chromeVisible(route: Route): Boolean = route == Route.Shell