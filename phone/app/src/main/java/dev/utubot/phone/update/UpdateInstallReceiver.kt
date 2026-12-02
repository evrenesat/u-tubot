package dev.utubot.phone.update

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageInstaller

/** Receives the install result; a failure text is shown in Settings, never spoken. */
class UpdateInstallReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        when (val status = intent.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE)) {
            PackageInstaller.STATUS_SUCCESS -> UpdateHub.update { it.copy(state = UpdateState.UpToDate) }
            PackageInstaller.STATUS_PENDING_USER_ACTION -> {
                val confirm = intent.getParcelableExtra(Intent.EXTRA_INTENT, Intent::class.java)
                if (confirm != null) {
                    confirm.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                    context.startActivity(confirm)
                }
            }
            else -> UpdateHub.update {
                it.copy(state = UpdateState.Failed(installFailure(status, intent.getStringExtra(PackageInstaller.EXTRA_STATUS_MESSAGE))))
            }
        }
    }

    companion object {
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
