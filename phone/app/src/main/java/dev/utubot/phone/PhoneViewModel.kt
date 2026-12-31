package dev.utubot.phone

import android.app.Application
import android.content.Context
import android.net.Uri
import android.os.Build
import android.util.Log
import androidx.appcompat.app.AppCompatDelegate
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import dev.utubot.phone.data.AppSettings
import dev.utubot.phone.data.AppSettingsStore
import dev.utubot.phone.data.Pairing
import dev.utubot.phone.data.PairingStore
import dev.utubot.phone.net.UtubotApi
import dev.utubot.phone.net.enrollLink
import dev.utubot.phone.net.serverOf
import dev.utubot.phone.qr.readQrFromImage
import dev.utubot.phone.stand.AndroidPowerSource
import dev.utubot.phone.stand.PowerWatch
import dev.utubot.phone.stand.StandController
import dev.utubot.phone.stand.StandEvent
import dev.utubot.phone.state.errorLine
import dev.utubot.phone.update.NO_CONNECTION_TEXT
import dev.utubot.phone.update.NotificationAction
import dev.utubot.phone.update.TapAction
import dev.utubot.phone.update.UPDATE_PREFS
import dev.utubot.phone.update.UpdateDownloader
import dev.utubot.phone.update.UpdateHub
import dev.utubot.phone.update.UpdateInstallReceiver
import dev.utubot.phone.update.UpdatePath
import dev.utubot.phone.update.UpdatePrompt
import dev.utubot.phone.update.UpdateState
import dev.utubot.phone.update.UpdateScheduler
import dev.utubot.phone.update.newerKnown
import dev.utubot.phone.update.notificationAction
import dev.utubot.phone.update.tapAction
import dev.utubot.phone.voice.ListeningController
import dev.utubot.phone.voice.ServiceVoiceControl
import dev.utubot.phone.voice.VoiceError
import dev.utubot.phone.voice.VoiceHub
import dev.utubot.phone.voice.VoiceService
import dev.utubot.phone.voice.effectiveScope
import dev.utubot.phone.voice.effectiveWakeOn
import dev.utubot.phone.voice.microphoneGranted
import dev.utubot.phone.voice.VoiceSettings
import dev.utubot.phone.voice.VoiceSettingsStore
import dev.utubot.phone.voice.VoiceStatus
import dev.utubot.phone.voice.WakeMode
import dev.utubot.phone.voice.remainingPauseMs
import dev.utubot.phone.voice.wakeModeOf
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.collectLatest
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.drop
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.flow.onEach
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

internal const val STAND_LOG_TAG = "UtubotStand"

class PhoneViewModel(application: Application) : AndroidViewModel(application) {
    private val pairingStore = PairingStore(application)
    private val voiceStore = VoiceSettingsStore(application)
    private val appStore = AppSettingsStore(application)

    private val pairingError = MutableStateFlow<String?>(null)
    val pairErrorText: StateFlow<String?> = pairingError.asStateFlow()

    private val paired = MutableStateFlow<Pairing?>(null)
    val pairing: StateFlow<Pairing?> = paired.asStateFlow()
    private val loaded = MutableStateFlow(false)
    val isLoaded: StateFlow<Boolean> = loaded.asStateFlow()

    private val settingsOpenFlow = MutableStateFlow(false)

    /** True while Settings is drawn over the page; the page itself stays in the composition. */
    val settingsOpen: StateFlow<Boolean> = settingsOpenFlow.asStateFlow()

    fun openSettings() {
        settingsOpenFlow.value = true
    }

    fun closeSettings() {
        settingsOpenFlow.value = false
    }

    private var pairJob: Job? = null

    private val listening = ListeningController(ServiceVoiceControl(application))
    private val micRequest = MutableStateFlow(false)

    private val standController = StandController(viewModelScope, log = { Log.i(STAND_LOG_TAG, it) })
    private val powerWatch = PowerWatch(AndroidPowerSource(application), standController::send)

    /** Whether the stand is on now; the route, the window and the listening scope all follow it. */
    val standOn: StateFlow<Boolean> =
        standController.state.map { it.on }.stateIn(viewModelScope, SharingStarted.Eagerly, false)

    /** True while the screen should ask for the microphone (the wake word needs it); the answer comes back through [micAnswered]. */
    val askMic: StateFlow<Boolean> = micRequest.asStateFlow()

    init {
        UpdateHub.attach(application)
        viewModelScope.launch {
            UpdateScheduler.schedulePeriodic(getApplication())
            UpdateScheduler.scheduleFirstCheck(getApplication())
        }
        viewModelScope.launch {
            combine(settingsOpenFlow, paired, appSettings) { open, pairing, app -> BlockedDecision(open || pairing == null, app.standOnCharger) }
                .collect { standController.send(StandEvent.Blocked(it.blocked)); standController.send(StandEvent.AutoSetting(it.autoOnCharger)) }
        }
        viewModelScope.launch {
            standController.state.map { it.on }.distinctUntilChanged().drop(1).collect(::listeningForStand)
        }
        viewModelScope.launch {
            val saved = pairingStore.pairing.first()
            paired.value = saved
            // The page is drawn only once both stored settings arrived, so a cold start keeps one Activity and one theme.
            voiceStore.settings.first()
            val app = appStore.settings.first()
            AppCompatDelegate.setDefaultNightMode(app.themeMode.nightMode)
            loaded.value = true
            openListening(ask = true)
        }
    }

    private data class BlockedDecision(val blocked: Boolean, val autoOnCharger: Boolean)

    /** The owner's Stand button, the back press that leaves the stand, and a touch of the screen. */
    fun standButton() = standController.send(StandEvent.Button)

    fun standExit() = standController.send(StandEvent.Back)

    fun touched() = standController.send(StandEvent.Touch)

    /** A change of the stand: the service is told the stand, then with the effective wake word on listening (re)starts while the
     *  app is on screen (Android 12 and later refuse a service started from the background, and the next open re-syncs), and with
     *  it off the wake word stops. */
    private fun listeningForStand(on: Boolean) {
        VoiceHub.standOn = on
        viewModelScope.launch {
            val wake = effectiveWakeOn(voiceStore.settings.first().wakeWordEnabled, on)
            if (wake) {
                if (VoiceHub.appVisible) openListening(ask = false)
            } else {
                listening.wakeToggled(false, paired.value != null, microphoneGranted(getApplication()))
            }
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
        if (UtubotApi.isPlainHttp(server)) {
            pairingError.value = "Use https. Plain http is not supported."
            return
        }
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
        openListening(ask = true)
    }

    fun forget() {
        listening.wakeToggled(false, paired = false, micGranted = false)
        viewModelScope.launch {
            pairingStore.clear()
            paired.value = null
        }
    }

    val voiceSettings: StateFlow<VoiceSettings> = voiceStore.settings
        .onEach { VoiceHub.setReleaseEnabled(it.releaseMicForOtherApps) }
        .stateIn(viewModelScope, SharingStarted.Eagerly, VoiceSettings())

    private val wakeModeFlow = MutableStateFlow(
        wakeModeOf(voiceSettings.value.wakeWordEnabled, voiceSettings.value.wakePausedUntilMs, System.currentTimeMillis()),
    )
    /** The wake word state on the wall clock: re-evaluated when the stored pause changes and once when it ends. */
    val wakeMode: StateFlow<WakeMode> = wakeModeFlow.asStateFlow()

    init {
        viewModelScope.launch {
            voiceSettings
                .map { it.wakeWordEnabled to it.wakePausedUntilMs }
                .distinctUntilChanged()
                .collectLatest { (enabled, pausedUntil) ->
                    while (true) {
                        val now = System.currentTimeMillis()
                        val mode = wakeModeOf(enabled, pausedUntil, now)
                        wakeModeFlow.value = mode
                        if (mode !is WakeMode.PausedUntil) break
                        val wait = remainingPauseMs(pausedUntil, now)
                        if (wait <= 0) break
                        delay(wait)
                    }
                }
        }
    }

    val voice: StateFlow<VoiceStatus> = VoiceHub.status
    val voiceError: StateFlow<VoiceError?> = VoiceHub.error

    fun saveVoiceSettings(value: VoiceSettings) {
        viewModelScope.launch {
            val before = voiceStore.settings.first().wakeWordEnabled
            voiceStore.save(value)
            if (value.wakeWordEnabled != before) toggleListening(value.wakeWordEnabled)
        }
    }

    fun setWakeEnabled(on: Boolean) {
        saveVoiceSettings(voiceSettings.value.copy(wakeWordEnabled = on))
    }

    fun pauseWake(minutes: Int) {
        VoiceService.pauseFor(getApplication(), minutes)
    }

    fun resumeWake() {
        VoiceService.resumeNow(getApplication())
    }

    val appSettings: StateFlow<AppSettings> = appStore.settings
        .stateIn(viewModelScope, SharingStarted.Eagerly, AppSettings())

    fun saveAppSettings(value: AppSettings) {
        viewModelScope.launch {
            appStore.save(value)
            UpdateScheduler.schedulePeriodic(getApplication())
            UpdateScheduler.scheduleFirstCheck(getApplication())
        }
    }

    /** Starts the wake word when the app opens (asking for the microphone first when it is missing), and wakes the service when
     *  it slept; never twice. */
    fun openListening(ask: Boolean) {
        viewModelScope.launch {
            val stored = voiceStore.settings.first()
            val wake = effectiveWakeOn(stored.wakeWordEnabled, standOn.value)
            val granted = microphoneGranted(getApplication())
            if (ask && wake && paired.value != null && !granted) {
                micRequest.value = true
            } else {
                listening.sync(
                    paired = paired.value != null,
                    wakeEnabled = wake,
                    micGranted = granted,
                    appVisible = VoiceHub.appVisible,
                    scope = effectiveScope(stored.listenScope, standOn.value),
                    sleeping = VoiceHub.sleeping.value,
                )
            }
        }
    }

    /** "Check now": the feed check and, when a newer build is found, the same pass as Install (the mobile-data question first when it applies). */
    fun checkUpdates() = startPass(installNow = true, UpdatePath.CheckNow)

    /** Install from Settings or the banner. Without the install permission the install question opens, even when asked before. */
    fun installUpdate() = requestInstall(UpdatePath.CheckNow)

    private fun requestInstall(path: UpdatePath) {
        val app = getApplication<Application>()
        if (!app.packageManager.canRequestPackageInstalls()) {
            UpdateHub.setPendingInstall(updatePrefs(), true)
            UpdateHub.showPrompt(UpdatePrompt.InstallPermission)
            return
        }
        startPass(installNow = true, path)
    }

    /** Offline runs fail at once with "No connection"; a queued pass would otherwise wait for a network without a word. */
    private fun startPass(installNow: Boolean, path: UpdatePath) {
        val app = getApplication<Application>()
        if (!UpdateScheduler.online(app)) {
            UpdateHub.update { it.copy(state = UpdateState.Failed(NO_CONNECTION_TEXT), lastCheckMs = System.currentTimeMillis()) }
            return
        }
        viewModelScope.launch {
            val latest = UpdateHub.status.value.latest
            val cached = latest != null && withContext(Dispatchers.IO) {
                UpdateDownloader.cachedIn(UpdateInstallReceiver.updatesDir(app), latest)
            }
            val wifi = appStore.settings.first().wifiOnly
            val known = newerKnown(latest, BuildConfig.VERSION_CODE)
            when (tapAction(wifi, UpdateScheduler.onUnmetered(app), cached, known)) {
                TapAction.Ask -> {
                    pendingPass = PendingPass(installNow, path)
                    tapMobileAsk.value = true
                }
                TapAction.Run -> UpdateScheduler.checkNow(app, installNow = installNow, path = path, mobileOk = false)
            }
        }
    }

    private class PendingPass(val installNow: Boolean, val path: UpdatePath)

    private val tapMobileAsk = MutableStateFlow<Boolean?>(null)

    /** Set while a pass waits for the mobile-data answer; null when no question is open. */
    val tapAsk: StateFlow<Boolean?> = tapMobileAsk.asStateFlow()

    private var pendingPass: PendingPass? = null

    /** The notification tap: the same as Install, from the notification. */
    fun updateTapped() = requestInstall(UpdatePath.Tap)

    /** The answer to the mobile-data question: "Use mobile data" allows the download; "Not now" still runs the pass without it. */
    fun tapMobileAnswer(mobileOk: Boolean) {
        tapMobileAsk.value = null
        val pass = pendingPass ?: return
        pendingPass = null
        UpdateScheduler.checkNow(getApplication(), installNow = pass.installNow, path = pass.path, mobileOk = mobileOk)
    }

    /** Resuming the app continues an install that waited for the install permission, once the permission is granted. */
    fun continuePendingInstall() {
        val prefs = updatePrefs()
        if (!UpdateHub.pendingInstall(prefs) || !getApplication<Application>().packageManager.canRequestPackageInstalls()) return
        UpdateHub.setPendingInstall(prefs, false)
        requestInstall(UpdatePath.CheckNow)
    }

    /** The main-screen question about updates: "Allow" and "Not now" both record it for this version and close it. */
    val updatePrompt: StateFlow<UpdatePrompt?> = UpdateHub.prompt

    fun answerUpdatePrompt(allowed: Boolean) {
        UpdateHub.answerPrompt(getApplication(), updatePrefs(), UpdateHub.status.value.latest, allowed)
    }

    /** "Allow" on the notification question: the system prompt the first time it can appear, else the app's notification page. */
    fun notificationAllow(): NotificationAction {
        val prefs = updatePrefs()
        val action = notificationAction(Build.VERSION.SDK_INT, UpdateHub.notificationsRequested(prefs))
        if (action == NotificationAction.Request) UpdateHub.markNotificationsRequested(prefs)
        return action
    }

    /** The app left the screen: the stand leaves with it, then listening follows the owner's scope — the stand's own scope ends
     *  with the stand, so "always" keeps the wake word with the screen off, as it did before the stand — then the power watch
     *  ends, the page's pause ends and the update bookkeeping stays. */
    fun backgrounded() {
        VoiceHub.appVisible = false
        standController.send(StandEvent.AppHidden)
        listening.hidden(appVisible = false, scope = voiceSettings.value.listenScope)
        powerWatch.stop()
        VoiceHub.pageLeft()
        UpdateHub.backgrounded(updatePrefs(), System.currentTimeMillis())
    }

    /** The app came to the screen: the power watch starts, the stand rule sees the app, listening starts as before, a stop the
     *  hide armed for a running capture is called off, and the scope "only on screen" reads [VoiceHub.appVisible]. */
    fun foregrounded() {
        VoiceHub.appVisible = true
        powerWatch.start()
        standController.send(StandEvent.AppVisible)
        openListening(ask = false)
        UpdateHub.foregrounded(updatePrefs())
    }

    private fun updatePrefs() = getApplication<Application>().getSharedPreferences(UPDATE_PREFS, Context.MODE_PRIVATE)

    /** The answer to the microphone request: a grant starts the wake word; a denial leaves it off until the next app open. */
    fun micAnswered() {
        micRequest.value = false
        openListening(ask = false)
    }

    private fun toggleListening(wake: Boolean) {
        val effective = effectiveWakeOn(wake, standOn.value)
        val granted = microphoneGranted(getApplication())
        if (effective && paired.value != null && !granted) {
            micRequest.value = true
        } else {
            listening.wakeToggled(effective, paired.value != null, granted)
        }
    }

    fun micTap() = VoiceService.tap(getApplication())
}

