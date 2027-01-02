package dev.utubot.phone.voice

import android.content.Context
import android.content.SharedPreferences

/** Keeps the sleeping flag across a process death: written when the service sleeps, read on start, cleared on a wake. */
class SleepPersist(private val prefs: SharedPreferences) {
    fun read(): Boolean = prefs.getBoolean(SLEEPING, false)

    fun write(on: Boolean) {
        prefs.edit().putBoolean(SLEEPING, on).apply()
    }

    fun clear() {
        prefs.edit().remove(SLEEPING).apply()
    }

    companion object {
        private const val PREFS_NAME = "utubot_sleep"
        private const val SLEEPING = "sleeping"

        fun open(context: Context): SleepPersist =
            SleepPersist(context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE))
    }
}
