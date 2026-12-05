package dev.utubot.phone

import android.Manifest
import android.graphics.Color
import android.os.Bundle
import androidx.activity.SystemBarStyle
import androidx.activity.enableEdgeToEdge
import androidx.appcompat.app.AppCompatActivity
import androidx.lifecycle.ViewModelProvider
import androidx.appcompat.app.AppCompatDelegate
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.runtime.LaunchedEffect
import androidx.activity.compose.setContent
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.ui.Modifier
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.compose.runtime.DisposableEffect
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.viewmodel.compose.viewModel
import dev.utubot.phone.shell.PhoneWebScreen
import dev.utubot.phone.ui.PairScreen
import dev.utubot.phone.ui.SettingsScreen
import androidx.activity.compose.BackHandler
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import android.content.Context
import android.content.Intent
import androidx.compose.ui.platform.LocalContext
import android.net.Uri
import android.provider.Settings
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.ui.unit.dp
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.ui.Alignment
import dev.utubot.phone.BuildConfig
import dev.utubot.phone.update.NotificationAction
import dev.utubot.phone.update.UPDATE_INSTALL_CONSUMED_EXTRA
import dev.utubot.phone.update.UPDATE_INSTALL_EXTRA
import dev.utubot.phone.update.UpdateHub
import dev.utubot.phone.update.UpdatePrompt
import dev.utubot.phone.update.bannerText
import dev.utubot.phone.update.mayInstallNow
import dev.utubot.phone.update.tapShouldRun
import dev.utubot.phone.voice.VoiceStatus

class MainActivity : AppCompatActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        enableEdgeToEdge(
            statusBarStyle = SystemBarStyle.auto(Color.TRANSPARENT, Color.TRANSPARENT),
            navigationBarStyle = SystemBarStyle.auto(Color.TRANSPARENT, Color.TRANSPARENT),
        )
        super.onCreate(savedInstanceState)
        onUpdateTap(intent, restored = savedInstanceState != null)
        setContent {
            MaterialTheme(colorScheme = if (isSystemInDarkTheme()) darkColorScheme() else lightColorScheme()) {
                Surface(modifier = Modifier.fillMaxSize().safeDrawingPadding()) {
                    PhoneApp()
                }
            }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        onUpdateTap(intent, restored = false)
    }

    /** The "update available" notification's tap: the Install path, once per intent. A restored Activity or a launch from history does not run it. */
    private fun onUpdateTap(intent: Intent?, restored: Boolean) {
        val tapped = tapShouldRun(
            hasInstallExtra = intent?.getBooleanExtra(UPDATE_INSTALL_EXTRA, false) == true,
            alreadyConsumed = intent?.getBooleanExtra(UPDATE_INSTALL_CONSUMED_EXTRA, false) == true,
            restored = restored,
            fromHistory = intent?.flags?.and(Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY) != 0,
        )
        if (!tapped || intent == null) return
        intent.putExtra(UPDATE_INSTALL_CONSUMED_EXTRA, true)
        ViewModelProvider(this)[PhoneViewModel::class.java].updateTapped()
    }
}

/** The main-screen strip for a waiting update; hidden during a voice turn (see [bannerText]). */
@Composable
private fun UpdateBanner(text: String, onInstall: () -> Unit, modifier: Modifier) {
    Surface(
        shape = RoundedCornerShape(16.dp),
        color = MaterialTheme.colorScheme.secondaryContainer,
        modifier = modifier.fillMaxWidth(),
    ) {
        Row(
            verticalAlignment = Alignment.CenterVertically,
            modifier = Modifier.padding(start = 12.dp, top = 4.dp, end = 4.dp, bottom = 4.dp),
        ) {
            Text(text, modifier = Modifier.weight(1f), style = MaterialTheme.typography.labelLarge)
            TextButton(onClick = onInstall) { Text("Install") }
        }
    }
}

/** The one question about updates; "Not now" and "Allow" both record the answer for this version. */
@Composable
private fun UpdatePromptDialog(which: UpdatePrompt, onAllow: () -> Unit, onNotNow: () -> Unit) {
    val (title, text, allow) = when (which) {
        UpdatePrompt.Notifications -> Triple(
            "Update notifications",
            "Allow u·tubot to show a notification when an update is ready? Without it, the banner on this screen is the only sign.",
            "Allow",
        )
        UpdatePrompt.InstallPermission -> Triple(
            "Install updates",
            "Allow u·tubot to install its own updates? You still confirm every install.",
            "Allow",
        )
    }
    AlertDialog(
        onDismissRequest = onNotNow,
        title = { Text(title) },
        text = { Text(text) },
        confirmButton = { TextButton(onClick = onAllow) { Text(allow) } },
        dismissButton = { TextButton(onClick = onNotNow) { Text("Not now") } },
    )
}

private fun Context.openInstallSettings() {
    startActivity(
        Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:$packageName"))
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
    )
}

private fun Context.openNotificationSettings() {
    startActivity(
        Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS)
            .putExtra(Settings.EXTRA_APP_PACKAGE, packageName)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
    )
}

/** Shows the installer's confirm screen only while the app is resumed and no voice turn is running; otherwise it waits for the notification. */
private fun Context.showUpdatePrompt(lifecycle: Lifecycle, voice: VoiceStatus) {
    if (!lifecycle.currentState.isAtLeast(Lifecycle.State.RESUMED) || !mayInstallNow(voice.state)) return
    UpdateHub.takeConfirm()?.let { startActivity(it) }
}

@Composable
private fun PhoneApp(vm: PhoneViewModel = viewModel()) {
    val pairing by vm.pairing.collectAsState()
    val loaded by vm.isLoaded.collectAsState()
    val voice by vm.voice.collectAsState()
    val voiceError by vm.voiceError.collectAsState()
    val voiceSettings by vm.voiceSettings.collectAsState()
    var showSettings by remember { mutableStateOf(false) }
    val pairError by vm.pairErrorText.collectAsState()
    val askMic by vm.askMic.collectAsState()
    val confirm by UpdateHub.confirm.collectAsState()
    val tapAsk by vm.tapAsk.collectAsState()
    val context = LocalContext.current
    val micPermission = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { vm.micAnswered() }
    LaunchedEffect(askMic) {
        if (askMic) micPermission.launch(Manifest.permission.RECORD_AUDIO)
    }
    val notifyPermission = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { }
    val updatePrompt by vm.updatePrompt.collectAsState()
    val updateStatus by UpdateHub.status.collectAsState()
    val banner = bannerText(updateStatus.state, updateStatus.latest, voice.state, BuildConfig.VERSION_CODE)

    val lifecycle = LocalLifecycleOwner.current.lifecycle
    LaunchedEffect(confirm, voice.state) {
        if (confirm != null) context.showUpdatePrompt(lifecycle, voice)
    }
    DisposableEffect(lifecycle, pairing) {
        val observer = LifecycleEventObserver { _, event ->
            when (event) {
                Lifecycle.Event.ON_RESUME -> {
                    vm.resume()
                    vm.openListening(ask = false)
                    context.showUpdatePrompt(lifecycle, vm.voice.value)
                    vm.continuePendingInstall()
                }
                Lifecycle.Event.ON_PAUSE -> vm.pause()
                Lifecycle.Event.ON_START -> vm.foregrounded()
                Lifecycle.Event.ON_STOP -> vm.backgrounded()
                else -> Unit
            }
        }
        lifecycle.addObserver(observer)
        onDispose {
            lifecycle.removeObserver(observer)
            vm.pause()
        }
    }

    if (!loaded) return
    LaunchedEffect(voiceSettings.themeMode) {
        AppCompatDelegate.setDefaultNightMode(voiceSettings.themeMode.nightMode)
    }
    if (pairing == null) {
        PairScreen(
            error = pairError,
            onPair = { server, code -> vm.pair(server, code) },
            onQr = vm::pairWithQrImage,
        )
    } else {
        Box(Modifier.fillMaxSize()) {
            PhoneWebScreen(
                pairing = pairing!!,
                voice = voice,
                voiceError = voiceError,
                wakeConfigured = voiceSettings.wakeWordConfigured,
                spokenDetail = voiceSettings.spokenDetail,
                themeMode = voiceSettings.themeMode,
                onTranscript = { showSettings = false },
                onMic = vm::micTap,
                onSettings = { showSettings = true },
            )
            if (banner != null) {
                UpdateBanner(
                    text = banner,
                    onInstall = vm::installUpdate,
                    modifier = Modifier.align(Alignment.TopCenter).padding(start = 8.dp, top = 56.dp, end = 8.dp),
                )
            }
            updatePrompt?.let { which ->
                UpdatePromptDialog(
                    which = which,
                    onAllow = {
                        val action = if (which == UpdatePrompt.Notifications) vm.notificationAllow() else NotificationAction.Request
                        vm.answerUpdatePrompt(allowed = true)
                        when {
                            which == UpdatePrompt.InstallPermission -> context.openInstallSettings()
                            action == NotificationAction.Request -> notifyPermission.launch(Manifest.permission.POST_NOTIFICATIONS)
                            else -> context.openNotificationSettings()
                        }
                    },
                    onNotNow = { vm.answerUpdatePrompt(allowed = false) },
                )
            }
            tapAsk?.let {
                AlertDialog(
                    onDismissRequest = { vm.tapMobileAnswer(false) },
                    text = { Text("Download over mobile data? Only on Wi-Fi is on and no Wi-Fi is connected.") },
                    confirmButton = { TextButton(onClick = { vm.tapMobileAnswer(true) }) { Text("Use mobile data") } },
                    dismissButton = { TextButton(onClick = { vm.tapMobileAnswer(false) }) { Text("Not now") } },
                )
            }
            if (showSettings) {
                BackHandler { showSettings = false }
                Surface(modifier = Modifier.fillMaxSize()) {
                    SettingsScreen(
                        settings = voiceSettings,
                        server = pairing?.server.orEmpty(),
                        onSave = vm::saveVoiceSettings,
                        onForget = { showSettings = false; vm.forget() },
                        onSendVoiceLog = vm::sendVoiceLog,
                        onBack = { showSettings = false },
                        onCheckUpdates = vm::checkUpdates,
                        onInstallUpdate = vm::installUpdate,
                    )
                }
            }
        }
    }
}
