package dev.utubot.phone.update

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.TextButton
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.compose.runtime.collectAsState
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import dev.utubot.phone.BuildConfig
import dev.utubot.phone.R
import dev.utubot.phone.data.AppSettings
import dev.utubot.phone.net.UtubotApi
import dev.utubot.phone.ui.ToggleRow
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import java.text.SimpleDateFormat
import java.util.Locale
import java.util.Date

/** The resource templates of the ready state: the version name and, when the notes have one, their first line. */
data class ReadyStrings(val withNotes: String, val noNotes: String)

/** The "App updates" block of Settings: versions, last check, state, the two toggles, and the install permission. */
@Composable
fun UpdateSettingsBlock(
    settings: AppSettings,
    server: String,
    onSave: (AppSettings) -> Unit,
    onCheckNow: () -> Unit,
    onInstallNow: () -> Unit,
    installedVersion: String = "${BuildConfig.VERSION_NAME} (code ${BuildConfig.VERSION_CODE})",
) {
    val readyStrings = ReadyStrings(
        stringResource(R.string.update_ready_with_notes),
        stringResource(R.string.update_ready_no_notes),
    )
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
    Text("Installed: $installedVersion", style = MaterialTheme.typography.bodyLarge)
    OutlinedButton(onClick = { whatsNewOpen = true }, modifier = Modifier.fillMaxWidth().height(52.dp)) { Text(stringResource(R.string.update_whats_new)) }
    if (whatsNewOpen) WhatsNewDialog(server, status.latest) { whatsNewOpen = false }
    Text("Latest known: ${status.latest?.let { "${it.versionName} (code ${it.versionCode})" } ?: "not checked yet"}", style = MaterialTheme.typography.bodyLarge)
    val latest = status.latest
    if (latest != null && newerKnown(latest, BuildConfig.VERSION_CODE) && latest.changelog.isNotEmpty()) {
        Text("What is new in ${latest.versionName}:", style = MaterialTheme.typography.titleSmall)
        latest.changelog.forEach { Text("- $it", style = MaterialTheme.typography.bodyMedium) }
    }
    Text("Last check: ${lastCheckText(status.lastCheckMs)}", style = MaterialTheme.typography.bodyLarge)
    Text("State: ${stateText(status.state, status.latest, readyStrings)}", style = MaterialTheme.typography.bodyLarge)
    ToggleRow("Update automatically", settings.autoUpdate) { onSave(settings.copy(autoUpdate = it)) }
    ToggleRow("Only on Wi-Fi", settings.wifiOnly) { onSave(settings.copy(wifiOnly = it)) }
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

/** The notes of the installed version and of the newer one when an update is known; fetched once when opened. */
@Composable
private fun WhatsNewDialog(server: String, latest: UpdateFeed?, onClose: () -> Unit) {
    val strings = WhatsNewStrings(
        stringResource(R.string.update_installed),
        stringResource(R.string.update_available),
        stringResource(R.string.update_no_notes),
    )
    var text by remember { mutableStateOf<String?>(null) }
    LaunchedEffect(server) {
        val base = runCatching { UtubotApi.parseBaseUrl(server) }.getOrNull()
        val releases = if (base == null) emptyList() else withContext(Dispatchers.IO) { UpdateChecker(OkHttpClient()).history(base) }
        text = whatIsNewText(
            installedRelease(releases, BuildConfig.VERSION_CODE, latest),
            BuildConfig.VERSION_NAME,
            latest,
            BuildConfig.VERSION_CODE,
            strings,
        )
    }
    AlertDialog(
        onDismissRequest = onClose,
        title = { Text(stringResource(R.string.update_whats_new)) },
        text = {
            Column(modifier = Modifier.verticalScroll(rememberScrollState())) {
                Text(text ?: stringResource(R.string.update_loading))
            }
        },
        confirmButton = { TextButton(onClick = onClose) { Text(stringResource(R.string.update_close)) } },
    )
}

internal fun lastCheckText(ms: Long): String =
    if (ms == 0L) "never" else SimpleDateFormat("yyyy-MM-dd HH:mm", Locale.US).format(Date(ms))

/** "Update X ready: <first line of its notes>", or "Update X ready (tap Install)" when the feed has no notes. */
internal fun readyText(latest: UpdateFeed?, strings: ReadyStrings): String {
    val name = latest?.versionName.orEmpty()
    val line = latest?.firstNoteLine().orEmpty()
    return if (line.isEmpty()) {
        String.format(Locale.ROOT, strings.noNotes, name)
    } else {
        String.format(Locale.ROOT, strings.withNotes, name, line)
    }
}

internal fun stateText(state: UpdateState, latest: UpdateFeed?, ready: ReadyStrings): String = when (state) {
    UpdateState.Idle -> "waiting for the first check"
    UpdateState.Checking -> "checking"
    UpdateState.UpToDate -> "up to date"
    UpdateState.Available -> "Update ${latest?.versionName.orEmpty()} available (tap Install to install it)"
    is UpdateState.Downloading -> "downloading ${state.percent}%"
    UpdateState.Ready -> readyText(latest, ready)
    UpdateState.Installing -> "installing"
    UpdateState.AwaitingConfirm -> "waiting for your confirmation"
    is UpdateState.Failed -> "failed: ${state.reason}"
}
