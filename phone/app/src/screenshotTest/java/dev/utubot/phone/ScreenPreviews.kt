package dev.utubot.phone

import android.content.res.Configuration
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.tooling.preview.Preview
import androidx.compose.ui.unit.dp
import com.android.tools.screenshot.PreviewTest
import dev.utubot.phone.data.AppSettings
import dev.utubot.phone.model.SettingsHit
import dev.utubot.phone.shell.ShellChrome
import dev.utubot.phone.shell.ShellError
import dev.utubot.phone.ui.MicButton
import dev.utubot.phone.ui.PairScreen
import dev.utubot.phone.ui.SettingsScreen
import dev.utubot.phone.update.MobileDataDialogPanel
import dev.utubot.phone.update.UpdateBanner
import dev.utubot.phone.update.UpdatePrompt
import dev.utubot.phone.update.UpdatePromptDialogPanel
import dev.utubot.phone.voice.MicStatus
import dev.utubot.phone.voice.SLEEP_NEVER
import dev.utubot.phone.voice.VoiceSettings
import dev.utubot.phone.voice.VoiceState
import dev.utubot.phone.voice.WakeMode
import java.time.Instant
import java.time.ZoneId

private const val PREVIEW_WIDTH_DP = 360
private const val PREVIEW_HEIGHT_DP = 800
private const val SETTINGS_HEIGHT_DP = 3000
private const val SEARCH_WIDTH_DP = 412
private const val SEARCH_HEIGHT_DP = 915
private const val DIALOG_MIN_WIDTH_DP = 280
private const val DIALOG_MAX_WIDTH_DP = 560
private const val FIXED_SERVER = "utubot.example.com"
private const val FIXED_INSTALLED_VERSION = "0.0.0 (code 0)"
private const val PAIR_ERROR = "Use https. Plain http is not supported."
private const val CHROME_ERROR = "Microphone permission is needed."
private const val SHELL_ERROR = "The server answered HTTP 503. Check the connection and the server."
private const val BANNER_TEXT = "Update 0.4.0 available"
private const val BANNER_TOP_DP = 56
private const val BANNER_SIDE_DP = 8
private val NO_OP_PAIR: (String, String) -> Unit = { _, _ -> }

@Composable
private fun PreviewSurface(content: @Composable () -> Unit) {
    MaterialTheme(colorScheme = if (isSystemInDarkTheme()) darkColorScheme() else lightColorScheme()) {
        Surface(modifier = Modifier.fillMaxSize()) { content() }
    }
}

@Composable
private fun PreviewDialog(content: @Composable () -> Unit) {
    PreviewSurface {
        Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
            Box(Modifier.widthIn(min = DIALOG_MIN_WIDTH_DP.dp, max = DIALOG_MAX_WIDTH_DP.dp)) { content() }
        }
    }
}

@PreviewTest
@Preview(widthDp = PREVIEW_WIDTH_DP, heightDp = PREVIEW_HEIGHT_DP, uiMode = Configuration.UI_MODE_NIGHT_NO)
@Preview(widthDp = PREVIEW_WIDTH_DP, heightDp = PREVIEW_HEIGHT_DP, uiMode = Configuration.UI_MODE_NIGHT_YES)
@Composable
private fun PairScreenEmptyPreview() {
    PreviewSurface {
        PairScreen(error = null, onPair = NO_OP_PAIR, onQr = {})
    }
}

@PreviewTest
@Preview(widthDp = PREVIEW_WIDTH_DP, heightDp = PREVIEW_HEIGHT_DP, uiMode = Configuration.UI_MODE_NIGHT_NO)
@Preview(widthDp = PREVIEW_WIDTH_DP, heightDp = PREVIEW_HEIGHT_DP, uiMode = Configuration.UI_MODE_NIGHT_YES)
@Composable
private fun PairScreenErrorPreview() {
    PreviewSurface {
        PairScreen(error = PAIR_ERROR, onPair = NO_OP_PAIR, onQr = {})
    }
}

@Composable
private fun SettingsPreview(settings: VoiceSettings) {
    PreviewSurface {
        SettingsScreen(
            settings = settings,
            appSettings = AppSettings(),
            server = FIXED_SERVER,
            onSave = {},
            onSaveApp = {},
            onForget = {},
            onBack = {},
            installedVersion = FIXED_INSTALLED_VERSION,
            debuggable = true,
        )
    }
}

@PreviewTest
@Preview(widthDp = PREVIEW_WIDTH_DP, heightDp = SETTINGS_HEIGHT_DP, uiMode = Configuration.UI_MODE_NIGHT_NO)
@Preview(widthDp = PREVIEW_WIDTH_DP, heightDp = SETTINGS_HEIGHT_DP, uiMode = Configuration.UI_MODE_NIGHT_YES)
@Composable
private fun SettingsScreenPreview() {
    SettingsPreview(VoiceSettings())
}

/** The sleep block with "Never" picked, the other state of the two new rows. */
@PreviewTest
@Preview(widthDp = PREVIEW_WIDTH_DP, heightDp = SETTINGS_HEIGHT_DP, uiMode = Configuration.UI_MODE_NIGHT_NO)
@Preview(widthDp = PREVIEW_WIDTH_DP, heightDp = SETTINGS_HEIGHT_DP, uiMode = Configuration.UI_MODE_NIGHT_YES)
@Composable
private fun SettingsScreenSleepNeverPreview() {
    SettingsPreview(VoiceSettings(sleepAfterMin = SLEEP_NEVER))
}

/** The Settings search results at the phone's 412 x 915 dp screen, from the server's ranked answer. */
@PreviewTest
@Preview(widthDp = SEARCH_WIDTH_DP, heightDp = SEARCH_HEIGHT_DP, uiMode = Configuration.UI_MODE_NIGHT_NO)
@Preview(widthDp = SEARCH_WIDTH_DP, heightDp = SEARCH_HEIGHT_DP, uiMode = Configuration.UI_MODE_NIGHT_YES)
@Composable
private fun SettingsSearchPreview() {
    PreviewSurface {
        SettingsScreen(
            settings = VoiceSettings(),
            appSettings = AppSettings(),
            server = FIXED_SERVER,
            initialQuery = "voice",
            indexSearch = { PREVIEW_VOICE_HITS },
            onSave = {},
            onSaveApp = {},
            onForget = {},
            onBack = {},
            installedVersion = FIXED_INSTALLED_VERSION,
            debuggable = true,
        )
    }
}

/** A tapped search result jumps to the Stand row and highlights it at 412 x 915 dp. */
@PreviewTest
@Preview(widthDp = SEARCH_WIDTH_DP, heightDp = SEARCH_HEIGHT_DP, uiMode = Configuration.UI_MODE_NIGHT_NO)
@Preview(widthDp = SEARCH_WIDTH_DP, heightDp = SEARCH_HEIGHT_DP, uiMode = Configuration.UI_MODE_NIGHT_YES)
@Composable
private fun SettingsSearchHitPreview() {
    PreviewSurface {
        SettingsScreen(
            settings = VoiceSettings(),
            appSettings = AppSettings(),
            server = FIXED_SERVER,
            initialHighlightKey = "phone.stand_on_charger",
            onSave = {},
            onSaveApp = {},
            onForget = {},
            onBack = {},
            installedVersion = FIXED_INSTALLED_VERSION,
            debuggable = true,
        )
    }
}

private val PREVIEW_VOICE_HITS = listOf(
    SettingsHit("phone.wake_word_enabled", "Wake word", "Voice", "", "path", "Voice"),
    SettingsHit("phone.listen_scope", "Listen only while u·tubot is on screen", "Voice", "", "path", "Voice"),
    SettingsHit("phone.release_mic_for_other_apps", "Release the microphone when another app records", "Voice", "", "path", "Voice"),
    SettingsHit("phone.sleep_after_min", "Sleep when unused", "Voice", "", "path", "Voice"),
    SettingsHit("phone.sleep_awake_charging", "Stay awake while charging", "Voice", "", "path", "Voice"),
    SettingsHit("phone.pause_listening", "Pause listening for 10 minutes", "Voice", "", "path", "Voice"),
    SettingsHit("phone.sensitivity", "Sensitivity", "Voice", "", "path", "Voice"),
    SettingsHit("phone.input_gain", "Input gain", "Voice", "", "path", "Voice"),
    SettingsHit("phone.mic_source", "Microphone source (debug build)", "Voice", "", "path", "Voice"),
    SettingsHit("phone.max_record_s", "Longest recording", "Voice", "", "path", "Voice"),
    SettingsHit("phone.spoken_detail", "Spoken answers", "Voice", "", "path", "Voice"),
    SettingsHit("phone.send_after_s", "Send after", "Voice", "", "path", "Voice"),
    SettingsHit("phone.prompt_timeout_s", "Prompt timeout", "Voice", "", "path", "Voice"),
)

@PreviewTest
@Preview(widthDp = PREVIEW_WIDTH_DP, heightDp = PREVIEW_HEIGHT_DP, uiMode = Configuration.UI_MODE_NIGHT_NO)
@Preview(widthDp = PREVIEW_WIDTH_DP, heightDp = PREVIEW_HEIGHT_DP, uiMode = Configuration.UI_MODE_NIGHT_YES)
@Composable
private fun ShellChromeListeningPreview() {
    PreviewSurface {
        Box(Modifier.fillMaxSize()) {
            ShellChrome(
                mic = MicStatus.Listening,
                wakeMode = WakeMode.On,
                zone = ZoneId.of("UTC"),
                errorText = null,
                onSettings = {},
                onDismissError = {},
                onWakeAction = {},
                onStand = {},
            )
        }
    }
}

@PreviewTest
@Preview(widthDp = PREVIEW_WIDTH_DP, heightDp = PREVIEW_HEIGHT_DP, uiMode = Configuration.UI_MODE_NIGHT_NO)
@Preview(widthDp = PREVIEW_WIDTH_DP, heightDp = PREVIEW_HEIGHT_DP, uiMode = Configuration.UI_MODE_NIGHT_YES)
@Composable
private fun ShellChromeOffPreview() {
    PreviewSurface {
        Box(Modifier.fillMaxSize()) {
            ShellChrome(
                mic = MicStatus.Off,
                wakeMode = WakeMode.On,
                zone = ZoneId.of("UTC"),
                errorText = null,
                onSettings = {},
                onDismissError = {},
                onWakeAction = {},
                onStand = {},
            )
        }
    }
}

@PreviewTest
@Preview(widthDp = PREVIEW_WIDTH_DP, heightDp = PREVIEW_HEIGHT_DP, uiMode = Configuration.UI_MODE_NIGHT_NO)
@Preview(widthDp = PREVIEW_WIDTH_DP, heightDp = PREVIEW_HEIGHT_DP, uiMode = Configuration.UI_MODE_NIGHT_YES)
@Composable
private fun ShellChromeReleasedPreview() {
    PreviewSurface {
        Box(Modifier.fillMaxSize()) {
            ShellChrome(
                mic = MicStatus.Released,
                wakeMode = WakeMode.On,
                zone = ZoneId.of("UTC"),
                errorText = null,
                onSettings = {},
                onDismissError = {},
                onWakeAction = {},
                onStand = {},
            )
        }
    }
}

@PreviewTest
@Preview(widthDp = PREVIEW_WIDTH_DP, heightDp = PREVIEW_HEIGHT_DP, uiMode = Configuration.UI_MODE_NIGHT_NO)
@Preview(widthDp = PREVIEW_WIDTH_DP, heightDp = PREVIEW_HEIGHT_DP, uiMode = Configuration.UI_MODE_NIGHT_YES)
@Composable
private fun ShellChromeUserPausedPreview() {
    PreviewSurface {
        Box(Modifier.fillMaxSize()) {
            ShellChrome(
                mic = MicStatus.UserPaused,
                wakeMode = WakeMode.On,
                zone = ZoneId.of("UTC"),
                errorText = null,
                onSettings = {},
                onDismissError = {},
                onWakeAction = {},
                onStand = {},
            )
        }
    }
}

@PreviewTest
@Preview(widthDp = PREVIEW_WIDTH_DP, heightDp = PREVIEW_HEIGHT_DP, uiMode = Configuration.UI_MODE_NIGHT_NO)
@Preview(widthDp = PREVIEW_WIDTH_DP, heightDp = PREVIEW_HEIGHT_DP, uiMode = Configuration.UI_MODE_NIGHT_YES)
@Composable
private fun ShellChromeSilentPreview() {
    PreviewSurface {
        Box(Modifier.fillMaxSize()) {
            ShellChrome(
                mic = MicStatus.Silent,
                wakeMode = WakeMode.On,
                zone = ZoneId.of("UTC"),
                errorText = null,
                onSettings = {},
                onDismissError = {},
                onWakeAction = {},
                onStand = {},
            )
        }
    }
}

@PreviewTest
@Preview(widthDp = PREVIEW_WIDTH_DP, heightDp = PREVIEW_HEIGHT_DP, uiMode = Configuration.UI_MODE_NIGHT_NO)
@Preview(widthDp = PREVIEW_WIDTH_DP, heightDp = PREVIEW_HEIGHT_DP, uiMode = Configuration.UI_MODE_NIGHT_YES)
@Composable
private fun ShellChromeWakePausedPreview() {
    PreviewSurface {
        Box(Modifier.fillMaxSize()) {
            ShellChrome(
                mic = MicStatus.Listening,
                wakeMode = WakeMode.PausedUntil(Instant.parse("2026-12-31T14:35:00Z").toEpochMilli()),
                zone = ZoneId.of("UTC"),
                errorText = null,
                onSettings = {},
                onDismissError = {},
                onWakeAction = {},
                onStand = {},
            )
        }
    }
}

@PreviewTest
@Preview(widthDp = PREVIEW_WIDTH_DP, heightDp = PREVIEW_HEIGHT_DP, uiMode = Configuration.UI_MODE_NIGHT_NO)
@Preview(widthDp = PREVIEW_WIDTH_DP, heightDp = PREVIEW_HEIGHT_DP, uiMode = Configuration.UI_MODE_NIGHT_YES)
@Composable
private fun ShellChromeWakeOffPreview() {
    PreviewSurface {
        Box(Modifier.fillMaxSize()) {
            ShellChrome(
                mic = MicStatus.Listening,
                wakeMode = WakeMode.Off,
                zone = ZoneId.of("UTC"),
                errorText = null,
                onSettings = {},
                onDismissError = {},
                onWakeAction = {},
                onStand = {},
            )
        }
    }
}

@PreviewTest
@Preview(widthDp = PREVIEW_WIDTH_DP, heightDp = PREVIEW_HEIGHT_DP, uiMode = Configuration.UI_MODE_NIGHT_NO)
@Preview(widthDp = PREVIEW_WIDTH_DP, heightDp = PREVIEW_HEIGHT_DP, uiMode = Configuration.UI_MODE_NIGHT_YES)
@Composable
private fun ShellChromeWakeMenuPreview() {
    PreviewSurface {
        Box(Modifier.fillMaxSize()) {
            ShellChrome(
                mic = MicStatus.Listening,
                wakeMode = WakeMode.On,
                zone = ZoneId.of("UTC"),
                errorText = null,
                onSettings = {},
                onDismissError = {},
                onWakeAction = {},
                onStand = {},
                menuStartOpen = true,
            )
        }
    }
}

@PreviewTest
@Preview(widthDp = PREVIEW_WIDTH_DP, heightDp = PREVIEW_HEIGHT_DP, uiMode = Configuration.UI_MODE_NIGHT_NO)
@Preview(widthDp = PREVIEW_WIDTH_DP, heightDp = PREVIEW_HEIGHT_DP, uiMode = Configuration.UI_MODE_NIGHT_YES)
@Composable
private fun ShellChromeErrorPreview() {
    PreviewSurface {
        Box(Modifier.fillMaxSize()) {
            ShellChrome(
                mic = MicStatus.Listening,
                wakeMode = WakeMode.On,
                zone = ZoneId.of("UTC"),
                errorText = CHROME_ERROR,
                onSettings = {},
                onDismissError = {},
                onWakeAction = {},
                onStand = {},
            )
        }
    }
}

@PreviewTest
@Preview(widthDp = PREVIEW_WIDTH_DP, heightDp = PREVIEW_HEIGHT_DP, uiMode = Configuration.UI_MODE_NIGHT_NO)
@Preview(widthDp = PREVIEW_WIDTH_DP, heightDp = PREVIEW_HEIGHT_DP, uiMode = Configuration.UI_MODE_NIGHT_YES)
@Composable
private fun ShellErrorPreview() {
    PreviewSurface {
        ShellError(message = SHELL_ERROR, voiceState = VoiceState.Idle, retrying = false, onRetry = {}, onSettings = {}, onMic = {})
    }
}

@PreviewTest
@Preview(widthDp = PREVIEW_WIDTH_DP, heightDp = PREVIEW_HEIGHT_DP, uiMode = Configuration.UI_MODE_NIGHT_NO)
@Preview(widthDp = PREVIEW_WIDTH_DP, heightDp = PREVIEW_HEIGHT_DP, uiMode = Configuration.UI_MODE_NIGHT_YES)
@Composable
private fun ShellErrorRetryingPreview() {
    PreviewSurface {
        ShellError(message = SHELL_ERROR, voiceState = VoiceState.Idle, retrying = true, onRetry = {}, onSettings = {}, onMic = {})
    }
}

@PreviewTest
@Preview(widthDp = PREVIEW_WIDTH_DP, heightDp = PREVIEW_HEIGHT_DP, uiMode = Configuration.UI_MODE_NIGHT_NO)
@Preview(widthDp = PREVIEW_WIDTH_DP, heightDp = PREVIEW_HEIGHT_DP, uiMode = Configuration.UI_MODE_NIGHT_YES)
@Composable
private fun ShellErrorStandPreview() {
    PreviewSurface {
        ShellError(
            message = SHELL_ERROR,
            voiceState = VoiceState.Idle,
            retrying = false,
            onRetry = {},
            onSettings = {},
            onMic = {},
            stand = true,
            standFailures = 1,
        )
    }
}

@PreviewTest
@Preview(widthDp = PREVIEW_WIDTH_DP, heightDp = PREVIEW_HEIGHT_DP, uiMode = Configuration.UI_MODE_NIGHT_NO)
@Preview(widthDp = PREVIEW_WIDTH_DP, heightDp = PREVIEW_HEIGHT_DP, uiMode = Configuration.UI_MODE_NIGHT_YES)
@Composable
private fun UpdateBannerPreview() {
    PreviewSurface {
        Box(Modifier.fillMaxSize()) {
            UpdateBanner(
                text = BANNER_TEXT,
                onInstall = {},
                modifier = Modifier.align(Alignment.TopCenter)
                    .padding(start = BANNER_SIDE_DP.dp, top = BANNER_TOP_DP.dp, end = BANNER_SIDE_DP.dp),
            )
        }
    }
}

@PreviewTest
@Preview(widthDp = PREVIEW_WIDTH_DP, heightDp = PREVIEW_HEIGHT_DP, uiMode = Configuration.UI_MODE_NIGHT_NO)
@Preview(widthDp = PREVIEW_WIDTH_DP, heightDp = PREVIEW_HEIGHT_DP, uiMode = Configuration.UI_MODE_NIGHT_YES)
@Composable
private fun UpdatePromptNotificationsPreview() {
    PreviewDialog {
        UpdatePromptDialogPanel(which = UpdatePrompt.Notifications, onAllow = {}, onNotNow = {})
    }
}

@PreviewTest
@Preview(widthDp = PREVIEW_WIDTH_DP, heightDp = PREVIEW_HEIGHT_DP, uiMode = Configuration.UI_MODE_NIGHT_NO)
@Preview(widthDp = PREVIEW_WIDTH_DP, heightDp = PREVIEW_HEIGHT_DP, uiMode = Configuration.UI_MODE_NIGHT_YES)
@Composable
private fun UpdatePromptInstallPermissionPreview() {
    PreviewDialog {
        UpdatePromptDialogPanel(which = UpdatePrompt.InstallPermission, onAllow = {}, onNotNow = {})
    }
}

@PreviewTest
@Preview(widthDp = PREVIEW_WIDTH_DP, heightDp = PREVIEW_HEIGHT_DP, uiMode = Configuration.UI_MODE_NIGHT_NO)
@Preview(widthDp = PREVIEW_WIDTH_DP, heightDp = PREVIEW_HEIGHT_DP, uiMode = Configuration.UI_MODE_NIGHT_YES)
@Composable
private fun MobileDataDialogPreview() {
    PreviewDialog {
        MobileDataDialogPanel(onUseMobileData = {}, onNotNow = {})
    }
}

@PreviewTest
@Preview(widthDp = PREVIEW_WIDTH_DP, heightDp = PREVIEW_HEIGHT_DP, uiMode = Configuration.UI_MODE_NIGHT_NO)
@Preview(widthDp = PREVIEW_WIDTH_DP, heightDp = PREVIEW_HEIGHT_DP, uiMode = Configuration.UI_MODE_NIGHT_YES)
@Composable
private fun MicButtonRecordingPreview() {
    PreviewSurface {
        Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
            MicButton(mic = VoiceState.Recording, onClick = {})
        }
    }
}

@PreviewTest
@Preview(widthDp = PREVIEW_WIDTH_DP, heightDp = PREVIEW_HEIGHT_DP, uiMode = Configuration.UI_MODE_NIGHT_NO)
@Preview(widthDp = PREVIEW_WIDTH_DP, heightDp = PREVIEW_HEIGHT_DP, uiMode = Configuration.UI_MODE_NIGHT_YES)
@Composable
private fun MicButtonTranscribingPreview() {
    PreviewSurface {
        Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
            MicButton(mic = VoiceState.Transcribing, onClick = {})
        }
    }
}
