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
import androidx.compose.material3.TextButton
import androidx.compose.runtime.LaunchedEffect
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
import dev.utubot.phone.net.UtubotApi
import dev.utubot.phone.voice.VoiceSettings
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import java.text.SimpleDateFormat
import java.util.Date

/** The "App updates" block of Settings: versions, last check, state, the two toggles, and the install permission. */
@Composable
fun UpdateSettingsBlock(
    settings: VoiceSettings,
    server: String,
    onSave: (VoiceSettings) -> Unit,
    onCheckNow: () -> Unit,
    onInstallNow: () -> Unit,
) {
    val context = LocalContext.current
    val status by UpdateHub.status.collectAsState()
    var whatsNewOpen by remember { mutableStateOf(false) }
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
    Text("Installed: ${BuildConfig.VERSION_NAME} (code ${BuildConfig.VERSION_CODE})", style = MaterialTheme.typography.bodyLarge)
    Text("Latest known: ${status.latest?.let { "${it.versionName} (code ${it.versionCode})" } ?: "not checked yet"}", style = MaterialTheme.typography.bodyLarge)
    Text("Last check: ${lastCheckText(status.lastCheckMs)}", style = MaterialTheme.typography.bodyLarge)
    Text("State: ${stateText(status.state, status.latest)}", style = MaterialTheme.typography.bodyLarge)
    OutlinedButton(onClick = { whatsNewOpen = true }, modifier = Modifier.fillMaxWidth().height(52.dp)) { Text("What is new") }
    if (whatsNewOpen) WhatsNewDialog(server, status.latest) { whatsNewOpen = false }
    ToggleLine("Update automatically", settings.autoUpdate) { onSave(settings.copy(autoUpdate = it)) }
    ToggleLine("Only on Wi-Fi", settings.wifiOnly) { onSave(settings.copy(wifiOnly = it)) }
    if (!allowed) {
        Text("Installs from this app are not allowed yet.", style = MaterialTheme.typography.bodySmall)
        OutlinedButton(onClick = { openInstallSettings(context) }, modifier = Modifier.fillMaxWidth().height(52.dp)) {
            Text("Allow installs from this app")
        }
    }
    if (newerKnown(status.latest, BuildConfig.VERSION_CODE)) {
        OutlinedButton(onClick = onInstallNow, modifier = Modifier.fillMaxWidth().height(52.dp)) { Text("Install") }
    }
    OutlinedButton(onClick = onCheckNow, modifier = Modifier.fillMaxWidth().height(52.dp)) { Text("Check now") }
    Spacer(Modifier.height(4.dp))
}

/** The notes of the installed version and of the newer one when an update is known; fetched once when opened. */
@Composable
private fun WhatsNewDialog(server: String, latest: UpdateFeed?, onClose: () -> Unit) {
    var text by remember { mutableStateOf<String?>(null) }
    LaunchedEffect(server) {
        val base = runCatching { UtubotApi.parseBaseUrl(server) }.getOrNull()
        val releases = if (base == null) emptyList() else withContext(Dispatchers.IO) { UpdateChecker(OkHttpClient()).history(base) }
        text = whatIsNewText(installedRelease(releases, BuildConfig.VERSION_CODE), BuildConfig.VERSION_NAME, latest, BuildConfig.VERSION_CODE)
    }
    AlertDialog(
        onDismissRequest = onClose,
        title = { Text("What is new") },
        text = { Text(text ?: "Loading...") },
        confirmButton = { TextButton(onClick = onClose) { Text("Close") } },
    )
}

private fun openInstallSettings(context: Context) {
    context.startActivity(
        Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:${context.packageName}"))
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
    )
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

/** "Update X ready: <first line of its notes>", or "Update X ready (tap Install)" when the feed has no notes. */
internal fun readyText(latest: UpdateFeed?): String {
    val name = latest?.versionName.orEmpty()
    val line = latest?.firstNoteLine().orEmpty()
    return if (line.isEmpty()) "Update $name ready (tap Install)" else "Update $name ready: $line"
}

internal fun stateText(state: UpdateState, latest: UpdateFeed?): String = when (state) {
    UpdateState.Idle -> "waiting for the first check"
    UpdateState.Checking -> "checking"
    UpdateState.UpToDate -> "up to date"
    UpdateState.Available -> "Update ${latest?.versionName.orEmpty()} available (tap Install to install it)"
    is UpdateState.Downloading -> "downloading ${state.percent}%"
    UpdateState.Ready -> readyText(latest)
    UpdateState.Installing -> "installing"
    UpdateState.AwaitingConfirm -> "waiting for your confirmation"
    is UpdateState.Failed -> "failed: ${state.reason}"
}
