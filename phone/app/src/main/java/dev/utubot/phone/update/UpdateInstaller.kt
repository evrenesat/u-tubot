package dev.utubot.phone.update

import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageInstaller
import android.os.Build
import java.io.File
import java.io.IOException

const val ACTION_INSTALL_RESULT = "dev.utubot.phone.update.INSTALL_RESULT"

/** Installs a verified APK through a [PackageInstaller] session; the result comes back to [UpdateInstallReceiver]. */
object UpdateInstaller {
    fun install(context: Context, apk: File) {
        UpdateHub.takeConfirm()
        UpdateNotifier.cancelInstall(context)
        val installer = context.packageManager.packageInstaller
        val params = PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL).apply {
            setAppPackageName(PHONE_PACKAGE)
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                setRequireUserAction(sessionUserAction())
            }
        }
        val id = installer.createSession(params)
        try {
            installer.openSession(id).use { session ->
                apk.inputStream().use { input ->
                    session.openWrite("update.apk", 0, apk.length()).use { out ->
                        input.copyTo(out)
                        session.fsync(out)
                    }
                }
                val intent = Intent(context, UpdateInstallReceiver::class.java).setAction(ACTION_INSTALL_RESULT)
                val flags = PendingIntent.FLAG_UPDATE_CURRENT or
                    (if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) PendingIntent.FLAG_MUTABLE else 0)
                val sender = PendingIntent.getBroadcast(context, id, intent, flags).intentSender
                session.commit(sender)
            }
        } catch (e: IOException) {
            installer.abandonSession(id)
            throw e
        }
    }
}
