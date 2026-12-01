package dev.utubot.phone

import android.os.Bundle
import androidx.activity.ComponentActivity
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
import dev.utubot.phone.ui.HomeScreen
import dev.utubot.phone.ui.PairScreen
import dev.utubot.phone.ui.SettingsScreen
import dev.utubot.phone.voice.VoiceState
import androidx.activity.compose.BackHandler
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            MaterialTheme {
                Surface(modifier = Modifier.fillMaxSize()) {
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
    val ui by vm.ui.collectAsState()
    val voice by vm.voice.collectAsState()
    val voiceError by vm.voiceError.collectAsState()
    val voiceSettings by vm.voiceSettings.collectAsState()
    var showSettings by remember { mutableStateOf(false) }
    val pairError by vm.pairErrorText.collectAsState()

    val lifecycle = LocalLifecycleOwner.current.lifecycle
    DisposableEffect(lifecycle, pairing) {
        val observer = LifecycleEventObserver { _, event ->
            when (event) {
                Lifecycle.Event.ON_RESUME -> vm.resume()
                Lifecycle.Event.ON_PAUSE -> vm.pause()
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
    if (pairing == null) {
        PairScreen(
            error = pairError,
            onPair = { server, code -> vm.pair(server, code) },
            onQr = vm::pairWithQrImage,
        )
    } else {
        if (showSettings) {
            BackHandler { showSettings = false }
            SettingsScreen(
                settings = voiceSettings,
                server = pairing?.server.orEmpty(),
                onSave = vm::saveVoiceSettings,
                onForget = { showSettings = false; vm.forget() },
                onBack = { showSettings = false },
            )
        } else {
            HomeScreen(
                ui = ui,
                voice = voice,
                voiceError = voiceError,
                wakeConfigured = voiceSettings.wakeWordConfigured,
                onMic = vm::micTap,
                onToggleListening = { if (voice.state == VoiceState.Idle) vm.startListening() else vm.stopListening() },
                onSettings = { showSettings = true },
                onAsk = { text, sent -> vm.ask(text, sent) },
            )
        }
    }
}
