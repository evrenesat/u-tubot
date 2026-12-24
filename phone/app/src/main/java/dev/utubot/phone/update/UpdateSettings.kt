package dev.utubot.phone.update

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.height
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Switch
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
import dev.utubot.phone.data.AppSettings
import java.text.SimpleDateFormat
import java.util.Date

/** The "App updates" block of Settings: versions, last check, state, the two toggles, and the install permission. */
@Composable
fun UpdateSettingsBlock(
    settings: AppSettings,
    onSave: (AppSettings) -> Unit,
    onCheckNow: () -> Unit,
    onInstallNow: () -> Unit,
    installedVersion: String = "${BuildConfig.VERSION_NAME} (code ${BuildConfig.VERSION_CODE})",
) {
    val context = LocalContext.current
    val status by UpdateHub.status.collectAsState()
    var allowed by remember { mutableStateOf(context.packageManager.canRequestPackageInstalls()) }
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    DisposableEffect(lifecycle) {
        val observer = LifecycleEventObserver { _, event ->
            if (event == Lifecycle.Event.ON_RESUME) allowed = context.packageManager.canRequestPackageInstalls()
        }
        lifecycle.addObserver(observer)
        onDispose { lifecycle.removeObserver(observer) }
    }
    Text("App updates", style = MaterialTheme.typography.titleMedium)
    Text("Installed: $installedVersion", style = MaterialTheme.typography.bodyLarge)
    Text("Latest known: ${status.latest?.let { "${it.versionName} (code ${it.versionCode})" } ?: "not checked yet"}", style = MaterialTheme.typography.bodyLarge)
    val latest = status.latest
    if (latest != null && newerKnown(latest, BuildConfig.VERSION_CODE) && latest.changelog.isNotEmpty()) {
        Text("What is new in ${latest.versionName}:", style = MaterialTheme.typography.titleSmall)
        latest.changelog.forEach { Text("- $it", style = MaterialTheme.typography.bodyMedium) }
    }
    Text("Last check: ${lastCheckText(status.lastCheckMs)}", style = MaterialTheme.typography.bodyLarge)
    Text("State: ${stateText(status.state, status.latest)}", style = MaterialTheme.typography.bodyLarge)
    ToggleLine("Update automatically", settings.autoUpdate) { onSave(settings.copy(autoUpdate = it)) }
    ToggleLine("Only on Wi-Fi", settings.wifiOnly) { onSave(settings.copy(wifiOnly = it)) }
    if (!allowed) {
        Text("Installs from this app are not allowed yet.", style = MaterialTheme.typography.bodySmall)
        OutlinedButton(onClick = { context.openInstallSettings() }, modifier = Modifier.fillMaxWidth().height(52.dp)) {
            Text("Allow installs from this app")
        }
    }
    if (newerKnown(status.latest, BuildConfig.VERSION_CODE)) {
        OutlinedButton(onClick = onInstallNow, modifier = Modifier.fillMaxWidth().height(52.dp)) { Text("Install") }
    }
    OutlinedButton(onClick = onCheckNow, modifier = Modifier.fillMaxWidth().height(52.dp)) { Text("Check now") }
    Spacer(Modifier.height(4.dp))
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

internal fun stateText(state: UpdateState, latest: UpdateFeed?): String = when (state) {
    UpdateState.Idle -> "waiting for the first check"
    UpdateState.Checking -> "checking"
    UpdateState.UpToDate -> "up to date"
    UpdateState.Available -> "Update ${latest?.versionName.orEmpty()} available (tap Install to install it)"
    is UpdateState.Downloading -> "downloading ${state.percent}%"
    UpdateState.Ready -> "Update ${latest?.versionName.orEmpty()} ready (tap Install)"
    UpdateState.Installing -> "installing"
    UpdateState.AwaitingConfirm -> "waiting for your confirmation"
    is UpdateState.Failed -> "failed: ${state.reason}"
}
