package dev.utubot.phone.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.RadioButton
import androidx.compose.material3.Slider
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import dev.utubot.phone.data.AppSettings
import dev.utubot.phone.update.UpdateSettingsBlock
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.platform.LocalContext
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.repeatOnLifecycle
import androidx.compose.ui.unit.dp
import dev.utubot.phone.voice.DEFAULT_INPUT_GAIN
import dev.utubot.phone.voice.applySliders
import dev.utubot.phone.voice.MAX_INPUT_GAIN
import dev.utubot.phone.voice.MAX_MAX_RECORD_S
import dev.utubot.phone.voice.MIN_INPUT_GAIN
import dev.utubot.phone.voice.MIN_MAX_RECORD_S
import dev.utubot.phone.voice.MicSource
import dev.utubot.phone.voice.MicStatus
import dev.utubot.phone.voice.VoiceService
import dev.utubot.phone.voice.MAX_PROMPT_TIMEOUT_S
import dev.utubot.phone.voice.MIN_PROMPT_TIMEOUT_S
import dev.utubot.phone.voice.Sensitivity
import dev.utubot.phone.voice.SpokenDetail
import dev.utubot.phone.voice.clampTimeout
import dev.utubot.phone.voice.promptTimeoutLabel
import dev.utubot.phone.voice.VoiceHub
import dev.utubot.phone.voice.VoiceSettings
import dev.utubot.phone.voice.bundledWakePhrase
import dev.utubot.phone.voice.clampInputGain
import dev.utubot.phone.voice.clampMaxRecord
import dev.utubot.phone.voice.wakeLevelsText
import dev.utubot.phone.BuildConfig
import dev.utubot.phone.voice.isDebuggable
import kotlinx.coroutines.delay
import kotlin.math.roundToInt

/** How often the diagnostics line reads the microphone and score counts while the screen is open. */
private const val DIAGNOSTICS_INTERVAL_MS = 500L
private const val GAIN_STEPS = 6
private const val WAKE_OFF = "Wake word off"

@Composable
fun SettingsScreen(
    settings: VoiceSettings,
    appSettings: AppSettings,
    server: String,
    onSave: (VoiceSettings) -> Unit,
    onSaveApp: (AppSettings) -> Unit,
    onForget: () -> Unit,
    onBack: () -> Unit,
    onCheckUpdates: () -> Unit = {},
    onInstallUpdate: () -> Unit = {},
    installedVersion: String = "${BuildConfig.VERSION_NAME} (code ${BuildConfig.VERSION_CODE})",
    debuggable: Boolean = LocalContext.current.isDebuggable(),
) {
    val context = LocalContext.current
    val phrase = remember { bundledWakePhrase(context) }
    var sensitivity by remember { mutableStateOf(settings.sensitivity) }
    var wake by remember { mutableStateOf(settings.wakeWordEnabled) }
    var maxRecord by remember { mutableStateOf(settings.maxRecordS.toString()) }
    var timeout by remember { mutableStateOf(settings.promptTimeoutS) }
    var spoken by remember { mutableStateOf(settings.spokenDetail) }
    var themeMode by remember { mutableStateOf(appSettings.themeMode) }
    var gain by remember { mutableStateOf(settings.inputGain) }
    var source by remember { mutableStateOf(settings.micSource) }
    var releaseMic by remember { mutableStateOf(settings.releaseMicForOtherApps) }
    var diagnostics by remember { mutableStateOf(WAKE_OFF) }
    var query by remember { mutableStateOf("") }
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    LaunchedEffect(wake, lifecycle) {
        if (!wake) return@LaunchedEffect
        lifecycle.repeatOnLifecycle(Lifecycle.State.RESUMED) {
            VoiceHub.meter?.tick()
            while (true) {
                val meter = VoiceHub.meter
                diagnostics = if (VoiceHub.detector == null || meter == null) {
                    WAKE_OFF
                } else {
                    "Wake word diagnostics: ${wakeLevelsText(meter.tick())}"
                }
                delay(DIAGNOSTICS_INTERVAL_MS)
            }
        }
    }
    val currentSettings by rememberUpdatedState(settings)
    val currentAppSettings by rememberUpdatedState(appSettings)
    fun persistSliders() = onSave(currentSettings.copy(sensitivity = sensitivity, inputGain = clampInputGain(gain)))
    fun save() {
        onSave(
            settings.copy(
                wakeWordEnabled = wake,
                sensitivity = sensitivity,
                maxRecordS = clampMaxRecord(maxRecord.toIntOrNull() ?: settings.maxRecordS),
                promptTimeoutS = clampTimeout(timeout),
                spokenDetail = spoken,
                micSource = source,
                inputGain = clampInputGain(gain),
                releaseMicForOtherApps = releaseMic,
            ),
        )
        onSaveApp(currentAppSettings.copy(themeMode = themeMode))
    }
    Column(
        modifier = Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(24.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Text("Settings", style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.Bold)
        OutlinedTextField(
            value = query,
            onValueChange = { query = it },
            label = { Text("Search settings") },
            singleLine = true,
            modifier = Modifier.fillMaxWidth(),
        )
        if (query.isBlank()) {
            Text("Server", style = MaterialTheme.typography.titleMedium)
            Text(server, style = MaterialTheme.typography.bodyMedium)
            TextButton(onClick = onForget) { Text("Unpair this phone") }
            Spacer(Modifier.height(8.dp))
            UpdateSettingsBlock(appSettings, onSaveApp, onCheckUpdates, onInstallUpdate, installedVersion)
            Spacer(Modifier.height(8.dp))
            Text("Voice", style = MaterialTheme.typography.titleMedium)
            ToggleRow(phrase?.let { "Wake word \"$it\"" } ?: "Wake word", wake) {
                wake = it
                onSave(currentSettings.copy(wakeWordEnabled = it))
            }
            ToggleRow("Release the microphone when another app records", releaseMic) {
                releaseMic = it
                onSave(currentSettings.copy(releaseMicForOtherApps = it))
            }
            Text(
                "Lets keyboard dictation, calls and other recorders use the microphone; listening resumes by itself.",
                style = MaterialTheme.typography.bodySmall,
            )
            val mic by VoiceHub.mic.collectAsState()
            Text("Microphone: ${mic.label}", style = MaterialTheme.typography.bodyLarge)
            if (mic != MicStatus.Off) {
                OutlinedButton(
                    onClick = { VoiceService.pauseForTenMinutes(context) },
                    modifier = Modifier.fillMaxWidth(),
                ) { Text("Pause listening for 10 minutes") }
            }
            Text(
                "The wake word listens while the app is running. Open the app once after a restart.",
                style = MaterialTheme.typography.bodySmall,
            )
            if (wake) {
                Text("Sensitivity: ${sensitivity.label}", style = MaterialTheme.typography.bodyLarge)
                Slider(
                    value = sensitivity.ordinal.toFloat(),
                    onValueChange = {
                        sensitivity = Sensitivity.entries[it.roundToInt().coerceIn(0, Sensitivity.entries.lastIndex)]
                        applySliders(VoiceHub.detector, sensitivity, gain)
                    },
                    onValueChangeFinished = { persistSliders() },
                    valueRange = 0f..Sensitivity.entries.lastIndex.toFloat(),
                    steps = Sensitivity.entries.size - 2,
                )
                Text(
                    "Higher wakes more easily, and wakes by mistake more often.",
                    style = MaterialTheme.typography.bodySmall,
                )
                Text("Input gain: ${"%.1f".format(gain)}x", style = MaterialTheme.typography.bodyLarge)
                Slider(
                    value = gain,
                    onValueChange = {
                        gain = clampInputGain(it)
                        applySliders(VoiceHub.detector, sensitivity, gain)
                    },
                    onValueChangeFinished = { persistSliders() },
                    valueRange = MIN_INPUT_GAIN..MAX_INPUT_GAIN,
                    steps = GAIN_STEPS,
                )
                Text(
                    "Raise it when the phone hears you quietly (${"%.1f".format(DEFAULT_INPUT_GAIN)}x is no change).",
                    style = MaterialTheme.typography.bodySmall,
                )
                Text(diagnostics, style = MaterialTheme.typography.bodySmall)
            }
            if (debuggable) {
                Text("Microphone source (debug build)", style = MaterialTheme.typography.titleMedium)
                MicSource.entries.filter { it != MicSource.Injected || debuggable }.forEach { option ->
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        RadioButton(selected = source == option, onClick = { source = option })
                        Text(option.label, style = MaterialTheme.typography.bodyLarge)
                    }
                }
            }
            OutlinedTextField(
                value = maxRecord,
                onValueChange = { maxRecord = it.filter(Char::isDigit).take(3) },
                label = { Text("Longest recording (seconds, $MIN_MAX_RECORD_S to $MAX_MAX_RECORD_S)") },
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                singleLine = true,
                modifier = Modifier.fillMaxWidth(),
            )
            Text("Spoken answers: ${spoken.label}", style = MaterialTheme.typography.titleMedium)
            SpokenDetail.entries.forEach { option ->
                Row(verticalAlignment = Alignment.CenterVertically) {
                    RadioButton(selected = spoken == option, onClick = { spoken = option })
                    Text(option.label, style = MaterialTheme.typography.bodyLarge)
                }
            }
            Text(
                "Off: nothing is read aloud. Short: the direct answer. Medium: the answer and the key facts. Full: reads the whole answer.",
                style = MaterialTheme.typography.bodySmall,
            )
            Text("Prompt timeout: ${promptTimeoutLabel(timeout)}", style = MaterialTheme.typography.bodyLarge)
            Slider(
                value = timeout.toFloat(),
                onValueChange = { timeout = it.roundToInt().coerceIn(MIN_PROMPT_TIMEOUT_S, MAX_PROMPT_TIMEOUT_S) },
                valueRange = MIN_PROMPT_TIMEOUT_S.toFloat()..MAX_PROMPT_TIMEOUT_S.toFloat(),
            )
            Text(
                "Stop and send after this many seconds of recording. Off means you stop it yourself.",
                style = MaterialTheme.typography.bodySmall,
            )
            Text("Theme", style = MaterialTheme.typography.titleMedium)
            ThemeMode.entries.forEach { option ->
                Row(verticalAlignment = Alignment.CenterVertically) {
                    RadioButton(selected = themeMode == option, onClick = { themeMode = option })
                    Text(option.label, style = MaterialTheme.typography.bodyLarge)
                }
            }
            Text(
                "A microphone source change applies the next time listening starts. (sliders are saved as you move them)",
                style = MaterialTheme.typography.bodySmall,
            )
        } else {
            val results = SettingsSearch.search(settingsRows(phrase), query)
            if (results.isEmpty()) {
                Text("No setting matches \"$query\"", style = MaterialTheme.typography.bodyMedium)
            }
            results.forEach { row ->
                Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
                    Text("${row.section} · ${row.title}", style = MaterialTheme.typography.bodyLarge)
                    if (row.help.isNotEmpty()) {
                        Text(row.help, style = MaterialTheme.typography.bodySmall)
                    }
                }
            }
        }
        OutlinedButton(
            onClick = { save(); onBack() },
            modifier = Modifier.fillMaxWidth().height(52.dp),
        ) { Text("Save") }
        TextButton(onClick = onBack) { Text("Back") }
    }
}

@Composable
private fun ToggleRow(label: String, value: Boolean, onChange: (Boolean) -> Unit) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        Text(label, style = MaterialTheme.typography.bodyLarge, modifier = Modifier.weight(1f))
        Switch(checked = value, onCheckedChange = onChange)
    }
}

/** Every row the Settings screen shows, with the help text under it: what the search field reads. */
private fun settingsRows(phrase: String?): List<SettingsRow> = listOf(
    SettingsRow("Server", "Server", ""),
    SettingsRow("Server", "Unpair this phone", ""),
    SettingsRow("App updates", "App updates", ""),
    SettingsRow("Voice", phrase?.let { "Wake word \"$it\"" } ?: "Wake word",
        "The wake word listens while the app is running. Open the app once after a restart."),
    SettingsRow("Voice", "Release the microphone when another app records",
        "Lets keyboard dictation, calls and other recorders use the microphone; listening resumes by itself."),
    SettingsRow("Voice", "Pause listening for 10 minutes", ""),
    SettingsRow("Voice", "Sensitivity", "Higher wakes more easily, and wakes by mistake more often."),
    SettingsRow("Voice", "Input gain", "Raise it when the phone hears you quietly (1.0x is no change)."),
    SettingsRow("Voice", "Microphone source (debug build)",
        "A microphone source change applies the next time listening starts."),
    SettingsRow("Voice", "Longest recording", ""),
    SettingsRow("Voice", "Spoken answers",
        "Off: nothing is read aloud. Short: the direct answer. Medium: the answer and the key facts. Full: reads the whole answer."),
    SettingsRow("Voice", "Prompt timeout",
        "Stop and send after this many seconds of recording. Off means you stop it yourself."),
    SettingsRow("Theme", "Theme", ""),
)
