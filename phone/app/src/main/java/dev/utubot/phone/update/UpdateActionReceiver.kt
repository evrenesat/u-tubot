package dev.utubot.phone.update

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent

/** The notification tap: download and install the announced build now. */
class UpdateActionReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        UpdateScheduler.checkNow(context, installNow = true)
    }
}
