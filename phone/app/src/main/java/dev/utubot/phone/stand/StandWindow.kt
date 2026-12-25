package dev.utubot.phone.stand

import android.view.Window
import android.view.WindowManager
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.WindowInsetsControllerCompat

/** The brightness that leaves the phone's own setting alone. */
const val BRIGHTNESS_SYSTEM = -1f

/** The brightness the stand dims the screen to. */
const val STAND_BRIGHTNESS = 0.3f

/** The three window settings the stand drives: the screen held on, its brightness, the system bars hidden. */
data class WindowSpec(val keepScreenOn: Boolean, val brightness: Float, val immersive: Boolean)

/** What the window does in the stand: off clears all three, on holds the screen on, dims it and hides the bars. */
fun windowSpec(standOn: Boolean): WindowSpec =
    if (standOn) WindowSpec(keepScreenOn = true, brightness = STAND_BRIGHTNESS, immersive = true)
    else WindowSpec(keepScreenOn = false, brightness = BRIGHTNESS_SYSTEM, immersive = false)

/** Puts one [WindowSpec] on a window; applying the same spec twice changes nothing the second time. */
fun applyWindowSpec(window: Window, spec: WindowSpec) {
    val attributes = window.attributes
    val keepOn = WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON
    attributes.flags = if (spec.keepScreenOn) attributes.flags or keepOn else attributes.flags and keepOn.inv()
    attributes.screenBrightness = spec.brightness
    window.attributes = attributes
    val bars = WindowCompat.getInsetsController(window, window.decorView)
    bars.setSystemBarsBehavior(WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE)
    if (spec.immersive) bars.hide(WindowInsetsCompat.Type.systemBars()) else bars.show(WindowInsetsCompat.Type.systemBars())
}

/** Where the stand's reconnect line sits; it moves with every retry, so the line does not burn in. */
enum class StandSpot { TopStart, BottomEnd, TopEnd, BottomStart }

/** The spot for a retry count: the count modulo the number of spots, so the next count is always a new spot. */
fun standErrorSpot(failures: Int): StandSpot = StandSpot.entries[failures.mod(StandSpot.entries.size)]