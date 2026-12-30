package dev.utubot.phone.update

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageInstaller
import androidx.core.content.IntentCompat
import java.io.File

/** Receives the install result; the confirm screen is offered to the app or the notification, never started from here. */
class UpdateInstallReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        UpdateHub.attach(context)
        val status = intent.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE)
        if (confirmIsStale(status)) {
            UpdateHub.takeConfirm()
            UpdateNotifier.cancelInstall(context)
        }
        when (status) {
            PackageInstaller.STATUS_PENDING_USER_ACTION -> {
                val confirm = IntentCompat.getParcelableExtra(intent, Intent.EXTRA_INTENT, Intent::class.java) ?: return
                confirm.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                UpdateNotifier.announceInstall(context, confirm)
                UpdateHub.update { it.copy(state = UpdateState.AwaitingConfirm) }
                UpdateHub.offerConfirm(confirm)
            }
            PackageInstaller.STATUS_SUCCESS -> {
                UpdateDownloader.clear(updatesDir(context))
                UpdateHub.update { it.copy(state = UpdateState.UpToDate) }
            }
            else -> {
                UpdateDownloader.clear(updatesDir(context))
                UpdateHub.update {
                    it.copy(state = UpdateState.Failed(installFailure(status, intent.getStringExtra(PackageInstaller.EXTRA_STATUS_MESSAGE))))
                }
            }
        }
    }

    companion object {
        fun updatesDir(context: Context): File = File(context.cacheDir, "updates")

        /** The Settings text for a failed install; a signature mismatch gets its own sentence. */
        fun installFailure(status: Int, message: String?): String {
            val text = message.orEmpty().lowercase()
            return when {
                status == PackageInstaller.STATUS_FAILURE_CONFLICT || "signature" in text ->
                    "signature mismatch: this build is signed with another key"
                status == PackageInstaller.STATUS_FAILURE_INCOMPATIBLE -> "the update is not compatible with this phone"
                status == PackageInstaller.STATUS_FAILURE_ABORTED -> "the install was cancelled"
                status == PackageInstaller.STATUS_FAILURE_BLOCKED -> "installs are blocked for this app"
                status == PackageInstaller.STATUS_FAILURE_STORAGE -> "not enough storage for the update"
                else -> "install failed (code $status)" + (message?.lineSequence()?.firstOrNull()?.take(120)?.let { ": $it" } ?: "")
            }
        }
    }
}
