package dev.utubot.phone.update

import android.content.Context
import android.content.Intent
import android.net.Uri
import android.provider.Settings
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.height
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Switch
import androidx.compose.material3.TextButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.compose.runtime.collectAsState
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import dev.utubot.phone.BuildConfig
import dev.utubot.phone.voice.VoiceSettings
import java.text.SimpleDateFormat
import java.util.Date

/** The "App updates" block of Settings: versions, last check, state, the two toggles, and the install permission. */
@Composable
fun UpdateSettingsBlock(
    settings: VoiceSettings,
    onSave: (VoiceSettings) -> Unit,
    onCheckNow: (wifiOnly: Boolean, mobileOk: Boolean) -> Unit,
    onInstallNow: (wifiOnly: Boolean, mobileOk: Boolean) -> Unit,
    onUnmeteredNow: () -> Boolean,
) {
    val context = LocalContext.current
    val status by UpdateHub.status.collectAsState()
    var allowed by remember { mutableStateOf(context.packageManager.canRequestPackageInstalls()) }
    var mobileAsk by remember { mutableStateOf<((Boolean) -> Unit)?>(null) }
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    DisposableEffect(lifecycle) {
        val observer = LifecycleEventObserver { _, event ->
            if (event == Lifecycle.Event.ON_RESUME) allowed = context.packageManager.canRequestPackageInstalls()
        }
        lifecycle.addObserver(observer)
        onDispose { lifecycle.removeObserver(observer) }
    }
    Text("App updates", style = MaterialTheme.typography.titleMedium)
    Text("Installed: ${BuildConfig.VERSION_NAME} (code ${BuildConfig.VERSION_CODE})", style = MaterialTheme.typography.bodyLarge)
    Text("Latest known: ${status.latest?.let { "${it.versionName} (code ${it.versionCode})" } ?: "not checked yet"}", style = MaterialTheme.typography.bodyLarge)
    Text("Last check: ${lastCheckText(status.lastCheckMs)}", style = MaterialTheme.typography.bodyLarge)
    Text("State: ${stateText(status.state)}", style = MaterialTheme.typography.bodyLarge)
    ToggleLine("Update automatically", settings.autoUpdate) { onSave(settings.copy(autoUpdate = it)) }
    ToggleLine("Only on Wi-Fi", settings.wifiOnly) { onSave(settings.copy(wifiOnly = it)) }
    if (!allowed) {
        Text("Installs from this app are not allowed yet.", style = MaterialTheme.typography.bodySmall)
        OutlinedButton(onClick = { openInstallSettings(context) }, modifier = Modifier.fillMaxWidth().height(52.dp)) {
            Text("Allow installs from this app")
        }
    }
    if (status.state == UpdateState.Available && !allowed && !permissionExplained(context)) {
        AlertDialog(
            onDismissRequest = { markPermissionExplained(context) },
            title = { Text("Install updates") },
            text = { Text("Allow u·tubot to install its own updates? You still confirm every install.") },
            confirmButton = {
                TextButton(onClick = {
                    markPermissionExplained(context)
                    openInstallSettings(context)
                }) { Text("Allow") }
            },
            dismissButton = { TextButton(onClick = { markPermissionExplained(context) }) { Text("Not now") } },
        )
    }
    if (!settings.autoUpdate && status.state == UpdateState.Available) {
        OutlinedButton(
            onClick = { askOrRun(settings.wifiOnly, onUnmeteredNow, { mobileAsk = it }) { onInstallNow(settings.wifiOnly, it) } },
            modifier = Modifier.fillMaxWidth().height(52.dp),
        ) { Text("Download and install") }
    }
    OutlinedButton(
        onClick = { askOrRun(settings.wifiOnly, onUnmeteredNow, { mobileAsk = it }) { onCheckNow(settings.wifiOnly, it) } },
        modifier = Modifier.fillMaxWidth().height(52.dp),
    ) { Text("Check now") }
    Spacer(Modifier.height(4.dp))
    mobileAsk?.let { ask ->
        AlertDialog(
            onDismissRequest = { mobileAsk = null },
            text = { Text("Download over mobile data? Only on Wi-Fi is on and no Wi-Fi is connected.") },
            confirmButton = { TextButton(onClick = { mobileAsk = null; ask(true) }) { Text("Use mobile data") } },
            dismissButton = { TextButton(onClick = { mobileAsk = null }) { Text("Not now") } },
        )
    }
}

private fun openInstallSettings(context: Context) {
    context.startActivity(
        Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:${context.packageName}"))
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
    )
}

private fun permissionExplained(context: Context): Boolean =
    context.getSharedPreferences(UPDATE_PREFS, Context.MODE_PRIVATE).getBoolean(PERMISSION_EXPLAINED, false)

private fun markPermissionExplained(context: Context) {
    context.getSharedPreferences(UPDATE_PREFS, Context.MODE_PRIVATE).edit().putBoolean(PERMISSION_EXPLAINED, true).apply()
}

private const val PERMISSION_EXPLAINED = "permission_explained"

/**
 * Runs [run] at once when "Only on Wi-Fi" is off or an unmetered network is up; otherwise [ask] shows the one question
 * and [run] gets the answer (true = mobile data allowed for this one check).
 */
private fun askOrRun(wifiOnly: Boolean, onUnmeteredNow: () -> Boolean, ask: (((Boolean) -> Unit)) -> Unit, run: (Boolean) -> Unit) {
    if (needsMobileConfirm(wifiOnly, onUnmeteredNow())) ask(run) else run(false)
}

@Composable
private fun ToggleLine(label: String, value: Boolean, onChange: (Boolean) -> Unit) {
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.SpaceBetween, modifier = Modifier.fillMaxWidth()) {
        Text(label, style = MaterialTheme.typography.bodyLarge)
        Switch(checked = value, onCheckedChange = onChange)
    }
}

internal fun lastCheckText(ms: Long): String =
    if (ms == 0L) "never" else SimpleDateFormat("yyyy-MM-dd HH:mm", java.util.Locale.US).format(Date(ms))

internal fun stateText(state: UpdateState): String = when (state) {
    UpdateState.Idle -> "waiting for the first check"
    UpdateState.Checking -> "checking"
    UpdateState.UpToDate -> "up to date"
    UpdateState.Available -> "update available (tap the notification or Check now to install)"
    is UpdateState.Downloading -> "downloading ${state.percent}%"
    UpdateState.Ready -> "ready, installs when the voice is idle"
    UpdateState.Installing -> "installing"
    is UpdateState.Failed -> "failed: ${state.reason}"
}
