package dev.utubot.phone.update

import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import androidx.core.app.NotificationCompat

private const val CHANNEL_ID = "updates"
private const val NOTIFICATION_ID = 2
private const val PREFS = "utubot_update"
private const val NOTIFIED_CODE = "notified_code"

/** Announces a newer build once per version; the tap installs it through [UpdateActionReceiver]. */
object UpdateNotifier {
    fun announce(context: Context, feed: UpdateFeed) {
        val prefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        if (!shouldNotify(prefs.getInt(NOTIFIED_CODE, 0), feed)) return
        val manager = context.getSystemService(NotificationManager::class.java)
        manager.createNotificationChannel(NotificationChannel(CHANNEL_ID, "App updates", NotificationManager.IMPORTANCE_LOW))
        val tap = PendingIntent.getBroadcast(
            context,
            0,
            Intent(context, UpdateActionReceiver::class.java),
            PendingIntent.FLAG_IMMUTABLE,
        )
        val notification = NotificationCompat.Builder(context, CHANNEL_ID)
            .setContentTitle("Update ${feed.versionName} available")
            .setContentText("Tap to download and install")
            .setSmallIcon(android.R.drawable.stat_sys_download_done)
            .setContentIntent(tap)
            .setAutoCancel(true)
            .setPriority(NotificationCompat.PRIORITY_LOW)
            .build()
        manager.notify(NOTIFICATION_ID, notification)
        prefs.edit().putInt(NOTIFIED_CODE, feed.versionCode).apply()
    }
}
