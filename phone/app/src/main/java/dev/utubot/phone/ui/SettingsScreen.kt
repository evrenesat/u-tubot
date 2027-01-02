package dev.utubot.phone.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.relocation.BringIntoViewRequester
import androidx.compose.foundation.relocation.bringIntoViewRequester
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.RadioButton
import androidx.compose.material3.Slider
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
import dev.utubot.phone.stand.STAND_IDLE_MS
import dev.utubot.phone.update.UpdateSettingsBlock
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.platform.LocalContext
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.repeatOnLifecycle
import androidx.compose.ui.unit.dp
import dev.utubot.phone.voice.INPUT_GAIN_HINT
import dev.utubot.phone.voice.applySliders
import dev.utubot.phone.voice.MAX_INPUT_GAIN
import dev.utubot.phone.voice.MAX_MAX_RECORD_S
import dev.utubot.phone.voice.MIN_INPUT_GAIN
import dev.utubot.phone.voice.MIN_MAX_RECORD_S
import dev.utubot.phone.voice.ListenScope
import dev.utubot.phone.voice.MicSource
import dev.utubot.phone.voice.MicStatus
import dev.utubot.phone.voice.VoiceService
import dev.utubot.phone.voice.MAX_PROMPT_TIMEOUT_S
import dev.utubot.phone.voice.MIN_PROMPT_TIMEOUT_S
import dev.utubot.phone.voice.Sensitivity
import dev.utubot.phone.voice.SpokenDetail
import dev.utubot.phone.voice.clampTimeout
import dev.utubot.phone.voice.promptTimeoutLabel
import dev.utubot.phone.voice.MAX_SEND_AFTER_S
import dev.utubot.phone.voice.MIN_SEND_AFTER_S
import dev.utubot.phone.voice.clampSendAfter
import dev.utubot.phone.voice.sendAfterLabel
import dev.utubot.phone.voice.SLEEP_CHOICES_MIN
import dev.utubot.phone.voice.SLEEP_NEVER
import dev.utubot.phone.voice.sleepChoiceLabel
import dev.utubot.phone.voice.VoiceHub
import dev.utubot.phone.voice.VoiceSettings
import dev.utubot.phone.voice.bundledWakePhrase
import dev.utubot.phone.voice.clampInputGain
import dev.utubot.phone.voice.wakeLevelsText
import dev.utubot.phone.BuildConfig
import dev.utubot.phone.model.SettingsHit
import dev.utubot.phone.net.UtubotApi
import dev.utubot.phone.voice.isDebuggable
import kotlinx.coroutines.delay
import kotlin.math.roundToInt

/** How often the diagnostics line reads the microphone and score counts while the screen is open. */
private const val DIAGNOSTICS_INTERVAL_MS = 500L
private const val GAIN_STEPS = 6
private const val WAKE_OFF = "Wake word off"
private const val MAX_RECORD_DIGITS = 3
private const val LISTEN_ON_SCREEN = "Listen only while u·tubot is on screen"
private const val LISTEN_ON_SCREEN_HELP =
    "Off: the wake word listens while the phone runs, also with the screen off. On: it stops when the app is not on screen."
private const val SEND_AFTER_HELP =
    "A spoken or typed question waits this long, with a Cancel, before it is sent. At once sends without waiting."
private const val WAKE_LISTENS_WHEN_RUNNING = "The wake word listens while the app is running. Open the app once after a restart."
private const val WAKE_LISTENS_ON_SCREEN = "The wake word listens while the app is on screen. Open the app once after a restart."
/** The wake word's search row help: the schema description plus its schema help, the same text the server index reads. */
private const val WAKE_WORD_SEARCH_HELP =
    "Wake word \"hey jarvis\". It listens while the app runs or only on screen. Open the app once after a restart. " +
        "The wake word listens while the app is running. The wake word listens while the app is on screen. Open the app once after a restart."
private const val MS_PER_SECOND = 1000L
private const val STAND_TITLE = "Stand"
private const val STAND_CHARGER_ROW = "Switch to stand when charging"
private const val SLEEP_TITLE = "Sleep when unused"
private const val SLEEP_CHARGER_ROW = "Stay awake while charging"
private const val SLEEP_HELP =
    "The phone stops listening and background updates after this long without use. Opening the app wakes it."

/** The stand row's help line: the idle of [STAND_IDLE_MS] in the seconds the owner waits. */
private fun standChargerHelp() =
    "When the phone charges, u·tubot is open and nobody touched it for ${STAND_IDLE_MS / MS_PER_SECOND} seconds."

/** The wake word's help line: where it listens depends on the scope. */
private fun wakeWordHelp(scope: ListenScope): String =
    if (scope == ListenScope.ForegroundOnly) WAKE_LISTENS_ON_SCREEN else WAKE_LISTENS_WHEN_RUNNING

/** The microphone source row's help line: the schema description plus its schema help, the same words the server index reads. */
private const val MIC_SOURCE_HELP =
    "A microphone source change applies the next time listening starts. Voice recognition: tuned for speech with a steady level. " +
        "Microphone: general source with automatic gain. Unprocessed: raw sound, quiet and noisy. Injected file: test builds only."

/** The short note a setting block shows when its controls are hidden by the screen state, or null when they are shown. */
internal fun hiddenSettingNote(key: String, wakeWordEnabled: Boolean, mic: MicStatus, debuggable: Boolean): String? = when (key) {
    "phone.mic_source" -> if (!debuggable) "Microphone source is shown only in debug builds." else null
    "phone.sensitivity" -> if (!wakeWordEnabled) "Turn on the wake word to change sensitivity." else null
    "phone.input_gain" -> if (!wakeWordEnabled) "Turn on the wake word to change input gain." else null
    "phone.pause_listening" -> when (mic) {
        MicStatus.Asleep -> "Wake up the microphone to pause listening."
        MicStatus.Off -> "Turn on listening to pause it for ten minutes."
        else -> null
    }
    else -> null
}

@Composable
fun SettingsScreen(
    settings: VoiceSettings,
    appSettings: AppSettings,
    server: String,
    token: String? = null,
    initialQuery: String = "",
    initialHighlightKey: String? = null,
    indexSearch: (suspend (String) -> List<SettingsHit>?)? = null,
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
    var sensitivityDrag by remember(settings.sensitivity) { mutableStateOf<Sensitivity?>(null) }
    var gainDrag by remember(settings.inputGain) { mutableStateOf<Float?>(null) }
    var timeoutDrag by remember(settings.promptTimeoutS) { mutableStateOf<Int?>(null) }
    var sendAfterDrag by remember(settings.sendAfterS) { mutableStateOf<Int?>(null) }
    var maxRecordText by remember(settings.maxRecordS) { mutableStateOf<String?>(null) }
    var sleepAfter by remember(settings.sleepAfterMin) { mutableStateOf(settings.sleepAfterMin) }
    var awakeCharging by remember(settings.sleepAwakeWhileCharging) { mutableStateOf(settings.sleepAwakeWhileCharging) }
    var diagnostics by remember { mutableStateOf(WAKE_OFF) }
    var query by remember { mutableStateOf(initialQuery) }
    var serverHits by remember { mutableStateOf<List<SettingsHit>?>(null) }
    var serverQuery by remember { mutableStateOf<String?>(null) }
    var highlightKey by remember { mutableStateOf(initialHighlightKey) }
    val sensitivity = sensitivityDrag ?: settings.sensitivity
    val gain = gainDrag ?: settings.inputGain
    val timeout = timeoutDrag ?: settings.promptTimeoutS
    val sendAfter = sendAfterDrag ?: settings.sendAfterS
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    val scrollState = rememberScrollState()
    val requesters = remember { mutableMapOf<String, BringIntoViewRequester>() }
    LaunchedEffect(query, server, token) {
        if (query.isBlank()) {
            serverHits = null
            serverQuery = null
            return@LaunchedEffect
        }
        val answer = if (indexSearch != null) {
            indexSearch(query)
        } else {
            val address = UtubotApi.parseBaseUrl(server)
            if (address == null || token.isNullOrBlank()) null else runCatching { UtubotApi(address, token).settingsIndex(query) }.getOrNull()
        }
        serverHits = answer
        serverQuery = query
    }
    LaunchedEffect(highlightKey, query) {
        val key = highlightKey
        if (key != null && query.isBlank()) {
            delay(50)
            requesters[key]?.bringIntoView()
        }
    }
    LaunchedEffect(settings.wakeWordEnabled, lifecycle) {
        if (!settings.wakeWordEnabled) return@LaunchedEffect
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
    fun saveSensitivity() = onSave(currentSettings.copy(sensitivity = sensitivity))
    fun saveGain() = onSave(currentSettings.copy(inputGain = clampInputGain(gain)))
    fun saveTimeout() = onSave(currentSettings.copy(promptTimeoutS = clampTimeout(timeout)))
    fun saveSendAfter() = onSave(currentSettings.copy(sendAfterS = clampSendAfter(sendAfter)))
    fun saveMaxRecord() {
        val text = maxRecordText ?: return
        val edited = maxRecordEdit(currentSettings, text)
        if (edited == currentSettings) maxRecordText = null
        onSave(edited)
    }
    Column(
        modifier = Modifier.fillMaxSize().verticalScroll(scrollState).padding(24.dp),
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
            SettingGroup("phone.server", highlightKey, requesters) {
                Text("Server", style = MaterialTheme.typography.titleMedium)
                Text(server, style = MaterialTheme.typography.bodyMedium)
            }
            SettingGroup("phone.unpair", highlightKey, requesters) {
                TextButton(onClick = onForget) { Text("Unpair this phone") }
            }
            Spacer(Modifier.height(8.dp))
            SettingGroup("phone.app_updates", highlightKey, requesters) {
                UpdateSettingsBlock(appSettings, server, onSaveApp, onCheckUpdates, onInstallUpdate, installedVersion)
            }
            Spacer(Modifier.height(8.dp))
            SettingGroup("phone.stand_on_charger", highlightKey, requesters) {
                Text(STAND_TITLE, style = MaterialTheme.typography.titleMedium)
                ToggleRow(STAND_CHARGER_ROW, appSettings.standOnCharger) { standOn ->
                    onSaveApp(currentAppSettings.copy(standOnCharger = standOn))
                }
                Text(standChargerHelp(), style = MaterialTheme.typography.bodySmall)
            }
            Spacer(Modifier.height(8.dp))
            Text("Voice", style = MaterialTheme.typography.titleMedium)
            SettingGroup("phone.wake_word_enabled", highlightKey, requesters) {
                ToggleRow(phrase?.let { "Wake word \"$it\"" } ?: "Wake word", settings.wakeWordEnabled) {
                    onSave(currentSettings.copy(wakeWordEnabled = it))
                }
            }
            SettingGroup("phone.listen_scope", highlightKey, requesters) {
                ToggleRow(LISTEN_ON_SCREEN, settings.listenScope == ListenScope.ForegroundOnly) { onScreenOnly ->
                    onSave(
                        currentSettings.copy(
                            listenScope = if (onScreenOnly) ListenScope.ForegroundOnly else ListenScope.Always,
                        ),
                    )
                }
                Text(LISTEN_ON_SCREEN_HELP, style = MaterialTheme.typography.bodySmall)
            }
            SettingGroup("phone.release_mic_for_other_apps", highlightKey, requesters) {
                ToggleRow("Release the microphone when another app records", settings.releaseMicForOtherApps) {
                    onSave(currentSettings.copy(releaseMicForOtherApps = it))
                }
                Text(
                    "Lets keyboard dictation, calls and other recorders use the microphone; listening resumes by itself.",
                    style = MaterialTheme.typography.bodySmall,
                )
            }
            SettingGroup("phone.sleep_after_min", highlightKey, requesters) {
                Text(SLEEP_TITLE, style = MaterialTheme.typography.titleMedium)
                (SLEEP_CHOICES_MIN + SLEEP_NEVER).forEach { choice ->
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        RadioButton(
                            selected = sleepAfter == choice,
                            onClick = {
                                sleepAfter = choice
                                onSave(currentSettings.copy(sleepAfterMin = choice))
                            },
                        )
                        Text(sleepChoiceLabel(choice), style = MaterialTheme.typography.bodyLarge)
                    }
                }
            }
            SettingGroup("phone.sleep_awake_charging", highlightKey, requesters) {
                ToggleRow(SLEEP_CHARGER_ROW, awakeCharging) { onCharging ->
                    awakeCharging = onCharging
                    onSave(currentSettings.copy(sleepAwakeWhileCharging = onCharging))
                }
            }
            Text(SLEEP_HELP, style = MaterialTheme.typography.bodySmall)
            val mic by VoiceHub.mic.collectAsState()
            Text("Microphone: ${mic.label}", style = MaterialTheme.typography.bodyLarge)
            if (mic == MicStatus.Asleep) {
                OutlinedButton(
                    onClick = { VoiceService.wake(context) },
                    modifier = Modifier.fillMaxWidth(),
                ) { Text("Wake up") }
            }
            SettingGroup("phone.pause_listening", highlightKey, requesters) {
                val note = hiddenSettingNote("phone.pause_listening", settings.wakeWordEnabled, mic, debuggable)
                if (note != null) {
                    Text(note, style = MaterialTheme.typography.bodySmall)
                } else {
                    OutlinedButton(
                        onClick = { VoiceService.pauseForTenMinutes(context) },
                        modifier = Modifier.fillMaxWidth(),
                    ) { Text("Pause listening for 10 minutes") }
                }
            }
            Text(wakeWordHelp(settings.listenScope), style = MaterialTheme.typography.bodySmall)
            SettingGroup("phone.sensitivity", highlightKey, requesters) {
                val note = hiddenSettingNote("phone.sensitivity", settings.wakeWordEnabled, mic, debuggable)
                if (note != null) {
                    Text(note, style = MaterialTheme.typography.bodySmall)
                } else {
                    Text("Sensitivity: ${sensitivity.label}", style = MaterialTheme.typography.bodyLarge)
                    Slider(
                        value = sensitivity.ordinal.toFloat(),
                        onValueChange = {
                            val value = Sensitivity.entries[it.roundToInt().coerceIn(0, Sensitivity.entries.lastIndex)]
                            sensitivityDrag = value
                            applySliders(VoiceHub.detector, value, gain)
                        },
                        onValueChangeFinished = { saveSensitivity() },
                        valueRange = 0f..Sensitivity.entries.lastIndex.toFloat(),
                        steps = Sensitivity.entries.size - 2,
                    )
                    Text(
                        "Higher wakes more easily, and wakes by mistake more often.",
                        style = MaterialTheme.typography.bodySmall,
                    )
                }
            }
            SettingGroup("phone.input_gain", highlightKey, requesters) {
                val note = hiddenSettingNote("phone.input_gain", settings.wakeWordEnabled, mic, debuggable)
                if (note != null) {
                    Text(note, style = MaterialTheme.typography.bodySmall)
                } else {
                    Text("Input gain: ${"%.1f".format(gain)}x", style = MaterialTheme.typography.bodyLarge)
                    Slider(
                        value = gain,
                        onValueChange = {
                            val value = clampInputGain(it)
                            gainDrag = value
                            applySliders(VoiceHub.detector, sensitivity, value)
                        },
                        onValueChangeFinished = { saveGain() },
                        valueRange = MIN_INPUT_GAIN..MAX_INPUT_GAIN,
                        steps = GAIN_STEPS,
                    )
                    Text(INPUT_GAIN_HINT, style = MaterialTheme.typography.bodySmall)
                }
            }
            if (settings.wakeWordEnabled) {
                Text(diagnostics, style = MaterialTheme.typography.bodySmall)
            }
            SettingGroup("phone.mic_source", highlightKey, requesters) {
                val note = hiddenSettingNote("phone.mic_source", settings.wakeWordEnabled, mic, debuggable)
                if (note != null) {
                    Text("Microphone source (debug build)", style = MaterialTheme.typography.titleMedium)
                    Text(note, style = MaterialTheme.typography.bodySmall)
                } else {
                    Text("Microphone source (debug build)", style = MaterialTheme.typography.titleMedium)
                    MicSource.entries.filter { it != MicSource.Injected || debuggable }.forEach { option ->
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            RadioButton(
                                selected = settings.micSource == option,
                                onClick = { onSave(currentSettings.copy(micSource = option)) },
                            )
                            Text(option.label, style = MaterialTheme.typography.bodyLarge)
                        }
                        Text(option.help, style = MaterialTheme.typography.bodySmall)
                    }
                }
            }
            SettingGroup("phone.max_record_s", highlightKey, requesters) {
                OutlinedTextField(
                    value = maxRecordText ?: settings.maxRecordS.toString(),
                    onValueChange = { maxRecordText = it.filter(Char::isDigit).take(MAX_RECORD_DIGITS) },
                    label = { Text("Longest recording (seconds, $MIN_MAX_RECORD_S to $MAX_MAX_RECORD_S)") },
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number, imeAction = ImeAction.Done),
                    keyboardActions = KeyboardActions(onDone = { saveMaxRecord() }),
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth().onFocusChanged { if (!it.isFocused) saveMaxRecord() },
                )
            }
            SettingGroup("phone.spoken_detail", highlightKey, requesters) {
                Text("Spoken answers: ${settings.spokenDetail.label}", style = MaterialTheme.typography.titleMedium)
                SpokenDetail.entries.forEach { option ->
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        RadioButton(
                            selected = settings.spokenDetail == option,
                            onClick = { onSave(currentSettings.copy(spokenDetail = option)) },
                        )
                        Text(option.label, style = MaterialTheme.typography.bodyLarge)
                    }
                }
                Text(
                    "Off: nothing is read aloud. Short: the direct answer. Medium: the answer and the key facts. Full: reads the whole answer.",
                    style = MaterialTheme.typography.bodySmall,
                )
            }
            SettingGroup("phone.send_after_s", highlightKey, requesters) {
                Text("Send after: ${sendAfterLabel(sendAfter)}", style = MaterialTheme.typography.bodyLarge)
                Slider(
                    value = sendAfter.toFloat(),
                    onValueChange = { sendAfterDrag = it.roundToInt().coerceIn(MIN_SEND_AFTER_S, MAX_SEND_AFTER_S) },
                    onValueChangeFinished = { saveSendAfter() },
                    valueRange = MIN_SEND_AFTER_S.toFloat()..MAX_SEND_AFTER_S.toFloat(),
                )
                Text(SEND_AFTER_HELP, style = MaterialTheme.typography.bodySmall)
            }
            SettingGroup("phone.prompt_timeout_s", highlightKey, requesters) {
                Text("Prompt timeout: ${promptTimeoutLabel(timeout)}", style = MaterialTheme.typography.bodyLarge)
                Slider(
                    value = timeout.toFloat(),
                    onValueChange = { timeoutDrag = it.roundToInt().coerceIn(MIN_PROMPT_TIMEOUT_S, MAX_PROMPT_TIMEOUT_S) },
                    onValueChangeFinished = { saveTimeout() },
                    valueRange = MIN_PROMPT_TIMEOUT_S.toFloat()..MAX_PROMPT_TIMEOUT_S.toFloat(),
                )
                Text(
                    "Stop and send after this many seconds of recording. Off means you stop it yourself.",
                    style = MaterialTheme.typography.bodySmall,
                )
            }
            SettingGroup("phone.theme_mode", highlightKey, requesters) {
                Text("Theme", style = MaterialTheme.typography.titleMedium)
                ThemeMode.entries.forEach { option ->
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        RadioButton(
                            selected = appSettings.themeMode == option,
                            onClick = { onSaveApp(currentAppSettings.copy(themeMode = option)) },
                        )
                        Text(option.label, style = MaterialTheme.typography.bodyLarge)
                    }
                }
            }
            Text(
                "A microphone source change applies the next time listening starts.",
                style = MaterialTheme.typography.bodySmall,
            )
        } else {
            val rows = settingsRows(phrase, settings.listenScope)
            val matches = SettingsSearch.results(rows, query, serverHits, serverQuery)
            if (matches.isEmpty()) {
                Text("No setting matches \"$query\"", style = MaterialTheme.typography.bodyMedium)
            }
            matches.forEach { match ->
                val row = match.row
                Column(
                    modifier = Modifier.fillMaxWidth().clickable {
                        query = ""
                        highlightKey = row.key
                    },
                    verticalArrangement = Arrangement.spacedBy(2.dp),
                ) {
                    Text("${row.section} · ${row.title}", style = MaterialTheme.typography.bodyLarge)
                    val detail = match.snippet.ifEmpty { row.help }
                    if (detail.isNotEmpty()) {
                        Text(detail, style = MaterialTheme.typography.bodySmall)
                    }
                }
            }
        }
        TextButton(onClick = onBack) { Text("Back") }
    }
}

/** One setting block that can be scrolled into view and highlighted after its search result is tapped. */
@Composable
private fun SettingGroup(
    key: String,
    highlightedKey: String?,
    requesters: MutableMap<String, BringIntoViewRequester>,
    content: @Composable () -> Unit,
) {
    val requester = remember(key) { BringIntoViewRequester() }
    requesters[key] = requester
    val modifier = Modifier
        .fillMaxWidth()
        .bringIntoViewRequester(requester)
        .then(
            if (highlightedKey == key) Modifier.background(MaterialTheme.colorScheme.secondaryContainer) else Modifier,
        )
    Column(modifier = modifier, verticalArrangement = Arrangement.spacedBy(12.dp)) { content() }
}

/** Every row the Settings screen shows, with the help text under it: what the search field reads. */
internal fun settingsRows(phrase: String?, scope: ListenScope): List<SettingsRow> = listOf(
    SettingsRow("Server", "Server", "The address of the server this phone is paired to.", "phone.server"),
    SettingsRow("Server", "Unpair this phone", "Remove the pairing and stop listening to this server.", "phone.unpair"),
    SettingsRow("App updates", "App updates", "Automatic updates, Wi-Fi only downloads, and checking for a new version.", "phone.app_updates"),
    SettingsRow(STAND_TITLE, STAND_CHARGER_ROW, standChargerHelp(), "phone.stand_on_charger"),
    SettingsRow("Voice", "Wake word", WAKE_WORD_SEARCH_HELP, "phone.wake_word_enabled"),
    SettingsRow("Voice", LISTEN_ON_SCREEN, LISTEN_ON_SCREEN_HELP, "phone.listen_scope"),
    SettingsRow("Voice", "Release the microphone when another app records",
        "Lets keyboard dictation, calls and other recorders use the microphone; listening resumes by itself.", "phone.release_mic_for_other_apps"),
    SettingsRow("Voice", SLEEP_TITLE, SLEEP_HELP, "phone.sleep_after_min"),
    SettingsRow("Voice", SLEEP_CHARGER_ROW,
        "Keep listening and updating while the phone charges, instead of sleeping when unused.", "phone.sleep_awake_charging"),
    SettingsRow("Voice", "Pause listening for 10 minutes",
        "Pause the microphone and the wake word for ten minutes, then listen again.", "phone.pause_listening"),
    SettingsRow("Voice", "Sensitivity", "Higher wakes more easily, and wakes by mistake more often.", "phone.sensitivity"),
    SettingsRow("Voice", "Input gain", INPUT_GAIN_HINT, "phone.input_gain"),
    SettingsRow("Voice", "Microphone source (debug build)", MIC_SOURCE_HELP, "phone.mic_source"),
    SettingsRow("Voice", "Longest recording", "The longest one recording may run, in seconds.", "phone.max_record_s"),
    SettingsRow("Voice", "Spoken answers",
        "Off: nothing is read aloud. Short: the direct answer. Medium: the answer and the key facts. Full: reads the whole answer.", "phone.spoken_detail"),
    SettingsRow("Voice", "Send after", SEND_AFTER_HELP, "phone.send_after_s"),
    SettingsRow("Voice", "Prompt timeout",
        "Stop and send after this many seconds of recording. Off means you stop it yourself.", "phone.prompt_timeout_s"),
    SettingsRow("Theme", "Theme", "Light, dark or follow the phone's theme.", "phone.theme_mode"),
)
