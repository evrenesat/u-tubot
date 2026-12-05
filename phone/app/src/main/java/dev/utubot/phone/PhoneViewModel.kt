package dev.utubot.phone

import android.app.Application
import android.net.Uri
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import dev.utubot.phone.data.AskStore
import dev.utubot.phone.data.Pairing
import dev.utubot.phone.data.PairingStore
import dev.utubot.phone.net.UtubotApi
import dev.utubot.phone.net.enrollLink
import dev.utubot.phone.net.serverOf
import dev.utubot.phone.qr.readQrFromImage
import dev.utubot.phone.state.PhoneModel
import dev.utubot.phone.state.PhoneUi
import dev.utubot.phone.state.errorLine
import dev.utubot.phone.voice.ListeningController
import dev.utubot.phone.voice.ServiceVoiceControl
import dev.utubot.phone.voice.VoiceHub
import dev.utubot.phone.voice.VoiceLog
import dev.utubot.phone.voice.VoiceLogBuffer
import dev.utubot.phone.voice.VoiceLogSender
import dev.utubot.phone.voice.VoiceService
import dev.utubot.phone.voice.microphoneGranted
import dev.utubot.phone.voice.VoiceSettings
import dev.utubot.phone.voice.VoiceSettingsStore
import dev.utubot.phone.voice.VoiceStatus
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.onEach
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

class PhoneViewModel(application: Application) : AndroidViewModel(application) {
    private val pairingStore = PairingStore(application)
    private val askStore = AskStore(application)
    private val model = PhoneModel(viewModelScope, { UtubotApi(it.baseUrl(), it.token) })

    val ui: StateFlow<PhoneUi> = model.ui

    private val pairingError = MutableStateFlow<String?>(null)
    val pairErrorText: StateFlow<String?> = pairingError.asStateFlow()

    private val paired = MutableStateFlow<Pairing?>(null)
    val pairing: StateFlow<Pairing?> = paired.asStateFlow()
    private val loaded = MutableStateFlow(false)
    val isLoaded: StateFlow<Boolean> = loaded.asStateFlow()

    private var pairJob: Job? = null

    private val listening = ListeningController(ServiceVoiceControl(application))
    private val micRequest = MutableStateFlow(false)

    /** True while the screen should ask for the microphone (the wake word needs it); the answer comes back through [micAnswered]. */
    val askMic: StateFlow<Boolean> = micRequest.asStateFlow()

    init {
        viewModelScope.launch {
            model.setAsks(askStore.asks.first())
            model.ui.map { it.asks }.distinctUntilChanged().collect { askStore.save(it) }
        }
        viewModelScope.launch {
            val saved = pairingStore.pairing.first()
            paired.value = saved
            saved?.let { model.connect(it) }
            loaded.value = true
            openListening(ask = true)
        }
    }

    fun pairWithQrImage(uri: Uri) {
        pairJob?.cancel()
        pairJob = viewModelScope.launch {
            pairingError.value = null
            try {
                val text = withContext(Dispatchers.IO) { readQrFromImage(getApplication(), uri) }
                val link = text?.let(::enrollLink)
                if (link == null) {
                    pairingError.value = "No u·tubot pairing QR found in that picture"
                    return@launch
                }
                val server = serverOf(link)
                val response = UtubotApi(server, null).enroll(link)
                finishPairing(Pairing(server.toString(), response.token, null))
            } catch (e: Exception) {
                pairingError.value = errorLine(e)
            }
        }
    }

    fun pair(server: String, code: String, device: String = "Phone") {
        val address = UtubotApi.parseBaseUrl(server)
        if (address == null) {
            pairingError.value = "Enter the server address, for example utubot.example.com"
            return
        }
        if (!code.trim().matches(Regex("\\d{6}"))) {
            pairingError.value = "The pairing code is 6 digits"
            return
        }
        pairJob?.cancel()
        pairJob = viewModelScope.launch {
            pairingError.value = null
            try {
                val response = UtubotApi(address, null).pair(code.trim(), device)
                finishPairing(Pairing(address.toString(), response.token, response.user))
            } catch (e: Exception) {
                pairingError.value = errorLine(e)
            }
        }
    }

    private suspend fun finishPairing(value: Pairing) {
        pairingStore.save(value)
        paired.value = value
        model.connect(value)
        model.resume()
        openListening(ask = true)
    }

    fun forget() {
        listening.wakeToggled(false, paired = false, micGranted = false)
        viewModelScope.launch {
            pairingStore.clear()
            paired.value = null
            model.disconnect()
        }
    }

    /** Sends the voice log now; [onDone] gets null when the server took it, else the text to show. */
    fun sendVoiceLog(onDone: (String?) -> Unit) {
        val value = paired.value ?: return onDone("Pair this phone first.")
        val server = UtubotApi.parseBaseUrl(value.server) ?: return onDone("Pair this phone first.")
        val sender = VoiceLogSender(VoiceLogBuffer.shared, { UtubotApi(server, value.token) }, { appVersion() })
        viewModelScope.launch {
            val result = runCatching { sender.sendNow() }
            onDone(result.exceptionOrNull()?.let { VoiceLog.failed("Voice log not sent", it); errorLine(it) }
                ?: if (result.getOrNull() == true) null else NOTHING_TO_SEND)
        }
    }

    private fun appVersion(): String = getApplication<Application>().packageManager
        .getPackageInfo(getApplication<Application>().packageName, 0).versionName.orEmpty()

    private val voiceStore = VoiceSettingsStore(application)
    val voiceSettings: StateFlow<VoiceSettings> = voiceStore.settings
        .onEach { VoiceHub.setReleaseEnabled(it.releaseMicForOtherApps) }
        .stateIn(viewModelScope, SharingStarted.Eagerly, VoiceSettings())
    val voice: StateFlow<VoiceStatus> = VoiceHub.status
    val voiceError: StateFlow<String?> = VoiceHub.error

    fun saveVoiceSettings(value: VoiceSettings) {
        viewModelScope.launch {
            val before = voiceStore.settings.first().wakeWordEnabled
            voiceStore.save(value)
            if (value.wakeWordEnabled != before) toggleListening(value.wakeWordEnabled)
        }
    }

    /** Starts the wake word when the app opens (asking for the microphone first when it is missing); never twice. */
    fun openListening(ask: Boolean) {
        viewModelScope.launch {
            val wake = voiceStore.settings.first().wakeWordEnabled
            val granted = microphoneGranted(getApplication())
            if (ask && wake && paired.value != null && !granted) {
                micRequest.value = true
            } else {
                listening.sync(paired.value != null, wake, granted)
            }
        }
    }

    /** The answer to the microphone request: a grant starts the wake word; a denial leaves it off until the next app open. */
    fun micAnswered() {
        micRequest.value = false
        openListening(ask = false)
    }

    private fun toggleListening(wake: Boolean) {
        val granted = microphoneGranted(getApplication())
        if (wake && paired.value != null && !granted) {
            micRequest.value = true
        } else {
            listening.wakeToggled(wake, paired.value != null, granted)
        }
    }

    fun micTap() = VoiceService.tap(getApplication())

    fun resume() = model.resume()

    fun pause() = model.pause()

    fun ask(question: String, onSent: () -> Unit = {}) = model.ask(question, onSent)
}

/** The text the Settings button shows when the voice log is empty and nothing was uploaded. */
const val NOTHING_TO_SEND = "Nothing to send"

private fun Pairing.baseUrl() = UtubotApi.parseBaseUrl(server)!!

