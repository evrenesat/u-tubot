package dev.utubot.phone

import android.app.Application
import android.content.Context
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
import dev.utubot.phone.update.TapAction
import dev.utubot.phone.update.UPDATE_PREFS
import dev.utubot.phone.update.NO_CONNECTION_TEXT
import dev.utubot.phone.update.UpdateHub
import dev.utubot.phone.update.UpdatePath
import dev.utubot.phone.update.UpdatePrompt
import dev.utubot.phone.update.UpdateState
import dev.utubot.phone.update.UpdateScheduler
import dev.utubot.phone.update.needsMobileConfirm
import dev.utubot.phone.update.tapAction
import dev.utubot.phone.voice.ListeningController
import dev.utubot.phone.voice.ServiceVoiceControl
import dev.utubot.phone.voice.VoiceHub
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

    private val listening = ListeningController(ServiceVoiceControl(application))
    private val micRequest = MutableStateFlow(false)

    /** True while the screen should ask for the microphone (the wake word needs it); the answer comes back through [micAnswered]. */
    val askMic: StateFlow<Boolean> = micRequest.asStateFlow()

    init {
        viewModelScope.launch {
            model.setAsks(askStore.asks.first())
            model.ui.map { it.asks }.distinctUntilChanged().collect { askStore.save(it) }
        }
        UpdateHub.attach(updatePrefs())
        viewModelScope.launch {
            UpdateScheduler.schedulePeriodic(getApplication())
            UpdateScheduler.scheduleFirstCheck(getApplication())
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
            UpdateScheduler.schedulePeriodic(getApplication())
            UpdateScheduler.scheduleFirstCheck(getApplication())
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

    /** "Check now": the feed is checked at once; with "Only on Wi-Fi" on, the Settings dialog asks first and [mobileOk] is that answer. */
    fun checkUpdates(mobileOk: Boolean = false) = runUpdatePass(installNow = true, mobileOk)

    /** "Install" in Settings or on the banner: the same pass, which downloads and opens the installer prompt. */
    fun installUpdate(mobileOk: Boolean = false) = runUpdatePass(installNow = true, mobileOk)

    /** Offline runs fail at once with "No connection"; a queued pass would otherwise wait for a network without a word. */
    private fun runUpdatePass(installNow: Boolean, mobileOk: Boolean) {
        if (!UpdateScheduler.online(getApplication())) {
            UpdateHub.update { it.copy(state = UpdateState.Failed(NO_CONNECTION_TEXT), lastCheckMs = System.currentTimeMillis()) }
            return
        }
        UpdateScheduler.checkNow(getApplication(), installNow = installNow, path = UpdatePath.CheckNow, mobileOk = mobileOk)
    }

    private val tapMobileAsk = MutableStateFlow<Boolean?>(null)

    /** Set while the notification tap waits for the mobile-data answer; null when no question is open. */
    val tapAsk: StateFlow<Boolean?> = tapMobileAsk.asStateFlow()

    /** The notification tap follows "Only on Wi-Fi": with no Wi-Fi it asks once, never downloads silently over mobile data. */
    fun updateTapped(unmeteredNow: Boolean) {
        viewModelScope.launch {
            val wifi = voiceStore.settings.first().wifiOnly
            when (tapAction(wifi, unmeteredNow)) {
                TapAction.Ask -> tapMobileAsk.value = true
                TapAction.Run -> UpdateScheduler.checkNow(getApplication(), installNow = true, path = UpdatePath.Tap, mobileOk = false)
            }
        }
    }

    fun tapMobileAnswer(mobileOk: Boolean) {
        tapMobileAsk.value = null
        if (mobileOk) UpdateScheduler.checkNow(getApplication(), installNow = true, path = UpdatePath.Tap, mobileOk = true)
    }

    /** The main-screen question about updates: "Allow" and "Not now" both record it for this version and close it. */
    val updatePrompt: StateFlow<UpdatePrompt?> = UpdateHub.prompt

    fun answerUpdatePrompt() {
        UpdateHub.answerPrompt(updatePrefs(), UpdateHub.status.value.latest)
    }

    /** The banner's Install: the same pass as the Settings button, with the mobile-data question first when it applies. */
    fun bannerInstall(unmeteredNow: Boolean) {
        viewModelScope.launch {
            val wifi = voiceStore.settings.first().wifiOnly
            if (needsMobileConfirm(wifi, unmeteredNow)) tapMobileAsk.value = true else installUpdate()
        }
    }

    fun backgrounded() = UpdateHub.backgrounded(updatePrefs(), System.currentTimeMillis())

    fun foregrounded() = UpdateHub.foregrounded(updatePrefs())

    private fun updatePrefs() = getApplication<Application>().getSharedPreferences(UPDATE_PREFS, Context.MODE_PRIVATE)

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

private fun Pairing.baseUrl() = UtubotApi.parseBaseUrl(server)!!

