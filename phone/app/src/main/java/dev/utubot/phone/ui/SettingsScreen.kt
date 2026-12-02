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
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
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
import dev.utubot.phone.voice.MAX_SILENCE_END_MS
import dev.utubot.phone.voice.MAX_PROMPT_TIMEOUT_S
import dev.utubot.phone.voice.MIN_INPUT_GAIN
import dev.utubot.phone.voice.MIN_SILENCE_END_MS
import dev.utubot.phone.voice.MIN_PROMPT_TIMEOUT_S
import dev.utubot.phone.voice.MicSource
import dev.utubot.phone.voice.SILENCE_END_STEP_MS
import dev.utubot.phone.voice.Sensitivity
import dev.utubot.phone.voice.VoiceHub
import dev.utubot.phone.voice.VoiceSettings
import dev.utubot.phone.voice.bundledWakePhrase
import dev.utubot.phone.voice.clampInputGain
import dev.utubot.phone.voice.clampSilenceEndMs
import dev.utubot.phone.voice.clampTimeout
import dev.utubot.phone.voice.wakeLevelsText
import android.content.pm.ApplicationInfo
import kotlinx.coroutines.delay
import kotlin.math.roundToInt

/** How often the diagnostics line reads the microphone and score counts while the screen is open. */
private const val DIAGNOSTICS_INTERVAL_MS = 500L
private const val GAIN_STEPS = 6
private const val WAKE_OFF = "Wake word off"

@Composable
fun SettingsScreen(
    settings: VoiceSettings,
    server: String,
    onSave: (VoiceSettings) -> Unit,
    onForget: () -> Unit,
    onBack: () -> Unit,
) {
    val context = LocalContext.current
    val phrase = remember { bundledWakePhrase(context) }
    var sensitivity by remember { mutableStateOf(settings.sensitivity) }
    var wake by remember { mutableStateOf(settings.wakeWordEnabled) }
    var timeout by remember { mutableStateOf(settings.promptTimeoutS.toString()) }
    var aloud by remember { mutableStateOf(settings.readAloud) }
    var themeMode by remember { mutableStateOf(settings.themeMode) }
    var gain by remember { mutableStateOf(settings.inputGain) }
    var silenceEnd by remember { mutableStateOf(settings.silenceEndMs) }
    var source by remember { mutableStateOf(settings.micSource) }
    val debuggable = context.applicationInfo.flags and ApplicationInfo.FLAG_DEBUGGABLE != 0
    var diagnostics by remember { mutableStateOf(WAKE_OFF) }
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
    fun persistSliders() = onSave(currentSettings.copy(sensitivity = sensitivity, inputGain = clampInputGain(gain)))
    fun save() = onSave(
        VoiceSettings(
            wakeWordEnabled = wake,
            sensitivity = sensitivity,
            promptTimeoutS = clampTimeout(timeout.toIntOrNull() ?: settings.promptTimeoutS),
            readAloud = aloud,
            themeMode = themeMode,
            micSource = source,
            inputGain = clampInputGain(gain),
            silenceEndMs = clampSilenceEndMs(silenceEnd),
        ),
    )
    Column(
        modifier = Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(24.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Text("Settings", style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.Bold)
        Text("Server", style = MaterialTheme.typography.titleMedium)
        Text(server, style = MaterialTheme.typography.bodyMedium)
        TextButton(onClick = onForget) { Text("Unpair this phone") }
        Spacer(Modifier.height(8.dp))
        Text("Voice", style = MaterialTheme.typography.titleMedium)
        ToggleRow(phrase?.let { "Wake word \"$it\"" } ?: "Wake word", wake) { wake = it }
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
            MicSource.entries.forEach { option ->
                Row(verticalAlignment = Alignment.CenterVertically) {
                    RadioButton(selected = source == option, onClick = { source = option })
                    Text(option.label, style = MaterialTheme.typography.bodyLarge)
                }
            }
        }
        OutlinedTextField(
            value = timeout,
            onValueChange = { timeout = it.filter(Char::isDigit).take(2) },
            label = { Text("Prompt timeout (seconds, $MIN_PROMPT_TIMEOUT_S to $MAX_PROMPT_TIMEOUT_S)") },
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
            singleLine = true,
            modifier = Modifier.fillMaxWidth(),
        )
        Text("Stop after silence: ${"%.2f".format(silenceEnd / 1000f)} s", style = MaterialTheme.typography.bodyLarge)
        Slider(
            value = silenceEnd.toFloat(),
            onValueChange = { silenceEnd = clampSilenceEndMs(it.roundToInt()) },
            onValueChangeFinished = { onSave(currentSettings.copy(silenceEndMs = clampSilenceEndMs(silenceEnd))) },
            valueRange = MIN_SILENCE_END_MS.toFloat()..MAX_SILENCE_END_MS.toFloat(),
            steps = (MAX_SILENCE_END_MS - MIN_SILENCE_END_MS) / SILENCE_END_STEP_MS - 1,
        )
        Text(
            "How long a pause ends your question. Applies from the next recording.",
            style = MaterialTheme.typography.bodySmall,
        )
        ToggleRow("Read answers aloud", aloud) { aloud = it }
        Text("Theme", style = MaterialTheme.typography.titleMedium)
        ThemeMode.entries.forEach { option ->
            Row(verticalAlignment = Alignment.CenterVertically) {
                RadioButton(selected = themeMode == option, onClick = { themeMode = option })
                Text(option.label, style = MaterialTheme.typography.bodyLarge)
            }
        }
        Text(
            "A wake word on or off change and a microphone source change apply when listening is started again. (sliders are saved as you move them)",
            style = MaterialTheme.typography.bodySmall,
        )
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
