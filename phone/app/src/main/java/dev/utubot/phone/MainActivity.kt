package dev.utubot.phone

import android.Manifest
import android.graphics.Color
import android.os.Bundle
import androidx.activity.SystemBarStyle
import androidx.activity.enableEdgeToEdge
import androidx.appcompat.app.AppCompatActivity
import androidx.appcompat.app.AppCompatDelegate
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.safeDrawingPadding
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

class MainActivity : AppCompatActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        enableEdgeToEdge(
            statusBarStyle = SystemBarStyle.auto(Color.TRANSPARENT, Color.TRANSPARENT),
            navigationBarStyle = SystemBarStyle.auto(Color.TRANSPARENT, Color.TRANSPARENT),
        )
        super.onCreate(savedInstanceState)
        setContent {
            MaterialTheme(colorScheme = if (isSystemInDarkTheme()) darkColorScheme() else lightColorScheme()) {
                Surface(modifier = Modifier.fillMaxSize().safeDrawingPadding()) {
                    PhoneApp()
                }
            }
        }
    }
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
    val micPermission = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { vm.micAnswered() }
    LaunchedEffect(askMic) {
        if (askMic) micPermission.launch(Manifest.permission.RECORD_AUDIO)
    }

    val lifecycle = LocalLifecycleOwner.current.lifecycle
    DisposableEffect(lifecycle, pairing) {
        val observer = LifecycleEventObserver { _, event ->
            when (event) {
                Lifecycle.Event.ON_RESUME -> {
                    vm.resume()
                    vm.openListening(ask = false)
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
            if (showSettings) {
                BackHandler { showSettings = false }
                Surface(modifier = Modifier.fillMaxSize()) {
                    SettingsScreen(
                        settings = voiceSettings,
                        server = pairing?.server.orEmpty(),
                        onSave = vm::saveVoiceSettings,
                        onForget = { showSettings = false; vm.forget() },
                        onBack = { showSettings = false },
                        onCheckUpdates = vm::checkUpdates,
                        onInstallUpdate = vm::installUpdate,
                    )
                }
            }
        }
    }
}
