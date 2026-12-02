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
import dev.utubot.phone.update.UpdateHub
import dev.utubot.phone.update.UpdateScheduler
import dev.utubot.phone.voice.VoiceHub
import dev.utubot.phone.voice.VoiceService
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
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

class PhoneViewModel(application: Application) : AndroidViewModel(application) {
    private val pairingStore = PairingStore(application)
    private val askStore = AskStore(application)
    private val voiceStore = VoiceSettingsStore(application)
    private val model = PhoneModel(viewModelScope, { UtubotApi(it.baseUrl(), it.token) })

    val ui: StateFlow<PhoneUi> = model.ui

    private val pairingError = MutableStateFlow<String?>(null)
    val pairErrorText: StateFlow<String?> = pairingError.asStateFlow()

    private val paired = MutableStateFlow<Pairing?>(null)
    val pairing: StateFlow<Pairing?> = paired.asStateFlow()
    private val loaded = MutableStateFlow(false)
    val isLoaded: StateFlow<Boolean> = loaded.asStateFlow()

    private var pairJob: Job? = null

    init {
        viewModelScope.launch {
            model.setAsks(askStore.asks.first())
            model.ui.map { it.asks }.distinctUntilChanged().collect { askStore.save(it) }
        }
        viewModelScope.launch {
            val wifi = voiceStore.settings.first().wifiOnly
            UpdateScheduler.schedulePeriodic(getApplication(), wifi)
            UpdateScheduler.scheduleFirstCheck(getApplication())
        }
        viewModelScope.launch {
            val saved = pairingStore.pairing.first()
            paired.value = saved
            saved?.let { model.connect(it) }
            loaded.value = true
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
    }

    fun forget() {
        stopListening()
        viewModelScope.launch {
            pairingStore.clear()
            paired.value = null
            model.disconnect()
        }
    }

    val voiceSettings: StateFlow<VoiceSettings> = voiceStore.settings
        .stateIn(viewModelScope, SharingStarted.Eagerly, VoiceSettings())
    val voice: StateFlow<VoiceStatus> = VoiceHub.status
    val voiceError: StateFlow<String?> = VoiceHub.error

    fun saveVoiceSettings(value: VoiceSettings) {
        viewModelScope.launch {
            voiceStore.save(value)
            UpdateScheduler.schedulePeriodic(getApplication(), value.wifiOnly)
        }
    }

    fun checkUpdates() = UpdateScheduler.checkNow(getApplication())

    fun installUpdate() = UpdateScheduler.checkNow(getApplication(), installNow = true)

    fun backgrounded() = UpdateHub.backgrounded(System.currentTimeMillis())

    fun foregrounded() = UpdateHub.foregrounded()

    fun startListening() = VoiceService.start(getApplication())

    fun stopListening() = VoiceService.stop(getApplication())

    fun micTap() = VoiceService.tap(getApplication())

    fun resume() = model.resume()

    fun pause() = model.pause()

    fun ask(question: String, onSent: () -> Unit = {}) = model.ask(question, onSent)
}

private fun Pairing.baseUrl() = UtubotApi.parseBaseUrl(server)!!

