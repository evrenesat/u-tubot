package dev.utubot.phone.stand

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.os.BatteryManager

/** One look at the power: whether the phone is on a charger, and its charge as a whole percent. */
data class PowerReading(val charging: Boolean, val percent: Int?)

/** Where the stand gets its power readings, so the rule can be tested without a phone. */
interface PowerSource {
    fun read(): PowerReading
    fun register(onReading: (PowerReading) -> Unit)
    fun unregister()
}

/** Whether the phone is on a charger: [android.os.BatteryManager.EXTRA_PLUGGED] of 0 means nothing is plugged in. */
fun isCharging(plugged: Int) = plugged != NOT_PLUGGED

/** The charge in whole percent, or null when the battery reports no scale to divide by. */
fun batteryPercent(level: Int, scale: Int): Int? = if (scale <= 0) null else level * FULL_PERCENT / scale

private const val NOT_PLUGGED = 0
private const val FULL_PERCENT = 100

/** The phone's own power: the sticky battery intent for a reading, one receiver for the changes. */
class AndroidPowerSource(private val context: Context) : PowerSource {
    private val filter = IntentFilter(Intent.ACTION_BATTERY_CHANGED)
    private var receiver: BroadcastReceiver? = null

    override fun read(): PowerReading = reading(context.registerReceiver(null, filter))

    override fun register(onReading: (PowerReading) -> Unit) {
        val listener =
            object : BroadcastReceiver() {
                override fun onReceive(context: Context, intent: Intent) {
                    onReading(reading(intent))
                }
            }
        receiver = listener
        context.registerReceiver(listener, filter, Context.RECEIVER_NOT_EXPORTED)
    }

    override fun unregister() {
        receiver?.let { context.unregisterReceiver(it) }
        receiver = null
    }

    private fun reading(intent: Intent?): PowerReading {
        if (intent == null) return PowerReading(charging = false, percent = null)
        val level = intent.getIntExtra(BatteryManager.EXTRA_LEVEL, 0)
        val scale = intent.getIntExtra(BatteryManager.EXTRA_SCALE, 0)
        val plugged = intent.getIntExtra(BatteryManager.EXTRA_PLUGGED, NOT_PLUGGED)
        return PowerReading(charging = isCharging(plugged), percent = batteryPercent(level, scale))
    }
}

/** Turns power readings into stand events: a change of charger, and the battery stepping down over the low mark. */
class PowerWatch(private val source: PowerSource, private val emit: (StandEvent) -> Unit) {
    private var charging: Boolean? = null
    private var percent: Int? = null
    private var started = false

    fun start() {
        if (started) return
        started = true
        reading(source.read())
        source.register(::reading)
    }

    fun stop() {
        if (!started) return
        started = false
        source.unregister()
    }

    private fun reading(reading: PowerReading) {
        val wasCharging = charging
        charging = reading.charging
        if (wasCharging != reading.charging) {
            emit(if (reading.charging) StandEvent.ChargerOn else StandEvent.ChargerOff)
        }
        val now = reading.percent
        val before = percent
        percent = now
        if (now != null && before != null && before > STAND_BATTERY_LOW_PERCENT && now <= STAND_BATTERY_LOW_PERCENT &&
            !reading.charging
        ) {
            emit(StandEvent.BatteryLow)
        }
    }
}