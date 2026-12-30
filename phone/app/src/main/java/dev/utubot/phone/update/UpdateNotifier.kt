package dev.utubot.phone.update

import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.provider.Settings
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import dev.utubot.phone.MainActivity

private const val CHANNEL_ID = "updates"
private const val NOTIFICATION_ID = 2
private const val CONFIRM_ID = 3
private const val PERMISSION_ID = 4
private const val NOTIFIED_CODE = "notified_code"

/** Request codes of the update notifications' PendingIntents; distinct from each other and from the voice notification's. */
const val UPDATE_TAP_REQUEST = 10
const val CONFIRM_REQUEST = 11
const val PERMISSION_REQUEST = 12

/** The update preferences: the notified version and the persisted last-background time. */
const val UPDATE_PREFS = "utubot_update"

/** The extra that makes the notification tap start the install from the app's own Activity. */
const val UPDATE_INSTALL_EXTRA = "dev.utubot.phone.update.INSTALL_NOW"

/** Set on the tap's intent once the Activity has acted on [UPDATE_INSTALL_EXTRA], so a recreated screen does not repeat it. */
const val UPDATE_INSTALL_CONSUMED_EXTRA = "dev.utubot.phone.update.INSTALL_NOW_CONSUMED"

/** Announces a newer build once per version; the tap opens the app, which starts the download and the installer prompt. */
object UpdateNotifier {
    fun announce(context: Context, feed: UpdateFeed) {
        val prefs = context.getSharedPreferences(UPDATE_PREFS, Context.MODE_PRIVATE)
        if (!shouldNotify(prefs.getInt(NOTIFIED_CODE, 0), feed)) return
        if (!NotificationManagerCompat.from(context).areNotificationsEnabled()) return
        val tap = PendingIntent.getActivity(
            context,
            UPDATE_TAP_REQUEST,
            Intent(context, MainActivity::class.java).putExtra(UPDATE_INSTALL_EXTRA, true),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
        )
        post(context, NOTIFICATION_ID, "Update ${feed.versionName} available", "Tap to download and install", tap)
        prefs.edit().putInt(NOTIFIED_CODE, feed.versionCode).apply()
    }

    /** The installer's own confirm screen as the tap target: the user still confirms the install there. */
    fun announceInstall(context: Context, confirm: Intent) {
        val tap = PendingIntent.getActivity(context, CONFIRM_REQUEST, confirm, PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        post(context, CONFIRM_ID, "Update ready", "Tap to confirm the install", tap)
    }

    fun cancelInstall(context: Context) {
        context.getSystemService(NotificationManager::class.java).cancel(CONFIRM_ID)
    }

    /** Automatic mode with no install permission: say so in a notification whose tap opens the system page. */
    fun announcePermission(context: Context) {
        val tap = PendingIntent.getActivity(
            context,
            PERMISSION_REQUEST,
            Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:${context.packageName}")).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
        )
        post(context, PERMISSION_ID, "Update ready, install not allowed", "Allow installs from u·tubot to install updates", tap)
    }

    private fun post(context: Context, id: Int, title: String, text: String, tap: PendingIntent) {
        if (!NotificationManagerCompat.from(context).areNotificationsEnabled()) return
        val manager = context.getSystemService(NotificationManager::class.java)
        manager.createNotificationChannel(NotificationChannel(CHANNEL_ID, "App updates", NotificationManager.IMPORTANCE_LOW))
        val notification = NotificationCompat.Builder(context, CHANNEL_ID)
            .setContentTitle(title)
            .setContentText(text)
            .setSmallIcon(android.R.drawable.stat_sys_download_done)
            .setContentIntent(tap)
            .setAutoCancel(true)
            .setPriority(NotificationCompat.PRIORITY_LOW)
            .build()
        manager.notify(id, notification)
    }
}
