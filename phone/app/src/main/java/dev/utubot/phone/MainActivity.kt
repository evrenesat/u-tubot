package dev.utubot.phone

import android.Manifest
import android.app.Activity
import android.content.Context
import android.content.Intent
import android.graphics.Color
import android.os.Bundle
import android.util.Log
import android.view.MotionEvent
import androidx.activity.SystemBarStyle
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.viewModels
import androidx.appcompat.app.AppCompatActivity
import androidx.appcompat.app.AppCompatDelegate
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.lifecycleScope
import androidx.lifecycle.viewmodel.compose.viewModel
import dev.utubot.phone.shell.PhoneWebScreen
import dev.utubot.phone.shell.ShellHolder
import dev.utubot.phone.stand.applyWindowSpec
import dev.utubot.phone.stand.windowSpec
import dev.utubot.phone.ui.PairScreen
import dev.utubot.phone.ui.Route
import dev.utubot.phone.ui.SettingsScreen
import dev.utubot.phone.ui.chromeVisible
import dev.utubot.phone.ui.routeOf
import dev.utubot.phone.update.MobileDataDialog
import dev.utubot.phone.update.ReadyStrings
import dev.utubot.phone.update.NotificationAction
import dev.utubot.phone.update.UPDATE_INSTALL_CONSUMED_EXTRA
import dev.utubot.phone.update.UPDATE_INSTALL_EXTRA
import dev.utubot.phone.update.UpdateBanner
import dev.utubot.phone.update.UpdateHub
import dev.utubot.phone.update.UpdatePrompt
import dev.utubot.phone.update.UpdatePromptDialog
import dev.utubot.phone.update.bannerText
import dev.utubot.phone.update.mayInstallNow
import dev.utubot.phone.update.openInstallSettings
import dev.utubot.phone.update.openNotificationSettings
import dev.utubot.phone.update.tapShouldRun
import dev.utubot.phone.voice.ListenScope
import dev.utubot.phone.voice.VoiceHub
import dev.utubot.phone.voice.WakeAction
import dev.utubot.phone.voice.VoiceStatus
import dev.utubot.phone.voice.effectiveScope
import dev.utubot.phone.voice.effectiveWakeOn
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.flow.filter
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.launch
import kotlinx.coroutines.withTimeoutOrNull

/** The debug-only intent extras the stand soak drives: the stand on, and a renderer crash. The soak sends them as String extras (`--es stand true`), read through [debugExtraOn]; `DebugExtraTest` pins both halves of that wire. */
const val STAND_EXTRA = "stand"
const val CRASH_RENDERER_EXTRA = "crash_renderer"

/** How long the stand extra waits for the shell route before it leaves a line in the log instead of pressing the stand. */
private const val STAND_EXTRA_WAIT_MS = 20_000L

/** Whether a debug extra acts: only a debug build ever does, whatever the intent carries. */
fun debugExtraAllowed(debug: Boolean, present: Boolean): Boolean = debug && present

/** How the soak's String extra reads: `am start --es stand true` puts the word "true", and only that word acts. */
fun debugExtraOn(value: String?): Boolean = value == "true"

class MainActivity : AppCompatActivity() {
    private val vm: PhoneViewModel by viewModels()

    /** Every touch on the screen reaches the stand rule, which wakes nothing and leaves a stand that is on. */
    override fun dispatchTouchEvent(ev: MotionEvent): Boolean {
        if (ev.actionMasked == MotionEvent.ACTION_DOWN) vm.touched()
        return super.dispatchTouchEvent(ev)
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        enableEdgeToEdge(
            statusBarStyle = SystemBarStyle.auto(Color.TRANSPARENT, Color.TRANSPARENT),
            navigationBarStyle = SystemBarStyle.auto(Color.TRANSPARENT, Color.TRANSPARENT),
        )
        super.onCreate(savedInstanceState)
        onUpdateTap(intent, restored = savedInstanceState != null)
        onDebugExtras(intent)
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
        onDebugExtras(intent)
    }

    /** The two debug extras of the stand soak, as String extras. A release build reads neither (see [debugExtraAllowed]). */
    private fun onDebugExtras(intent: Intent?) {
        if (intent == null) return
        if (debugExtraAllowed(BuildConfig.DEBUG, debugExtraOn(intent.getStringExtra(STAND_EXTRA)))) onStandExtra()
        if (debugExtraAllowed(BuildConfig.DEBUG, debugExtraOn(intent.getStringExtra(CRASH_RENDERER_EXTRA)))) ShellHolder.current?.crashRenderer()
    }

    /** The stand press of the extra, once the shell route is up: a cold start is still reading the pairing then. The wait is bounded, so an extra that never reaches the shell leaves a line in the log, not silence. */
    private fun onStandExtra() {
        lifecycleScope.launch {
            val reached = withTimeoutOrNull(STAND_EXTRA_WAIT_MS) {
                combine(vm.isLoaded, vm.pairing, vm.settingsOpen, vm.standOn) { loaded, pairing, settings, stand ->
                    routeOf(loaded, pairing != null, settings, stand)
                }
                    .filter { it == Route.Shell }
                    .first()
            }
            if (reached == null) {
                Log.i(STAND_LOG_TAG, "stand: extra gave up (no shell route in ${STAND_EXTRA_WAIT_MS / 1000} s)")
                return@launch
            }
            vm.standButton()
        }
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

/** Shows the installer's confirm screen only while the app is resumed, no voice turn is running and the stand is off; otherwise it waits. */
private fun Context.showUpdatePrompt(lifecycle: Lifecycle, voice: VoiceStatus, standOn: Boolean) {
    if (!lifecycle.currentState.isAtLeast(Lifecycle.State.RESUMED) || !mayInstallNow(voice.state, standOn)) return
    UpdateHub.takeConfirm()?.let { startActivity(it) }
}

@Composable
private fun PhoneApp(vm: PhoneViewModel = viewModel()) {
    val pairing by vm.pairing.collectAsState()
    val loaded by vm.isLoaded.collectAsState()
    val voice by vm.voice.collectAsState()
    val voiceError by vm.voiceError.collectAsState()
    val voiceSettings by vm.voiceSettings.collectAsState()
    val wakeMode by vm.wakeMode.collectAsState()
    val appSettings by vm.appSettings.collectAsState()
    val settingsOpen by vm.settingsOpen.collectAsState()
    val standOn by vm.standOn.collectAsState()
    val pairError by vm.pairErrorText.collectAsState()
    val askMic by vm.askMic.collectAsState()
    val confirm by UpdateHub.confirm.collectAsState()
    val tapAsk by vm.tapAsk.collectAsState()
    val context = LocalContext.current
    val window = (context as? Activity)?.window
    val micPermission = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { vm.micAnswered() }
    LaunchedEffect(askMic) {
        if (askMic) micPermission.launch(Manifest.permission.RECORD_AUDIO)
    }
    val notifyPermission = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { }
    val updatePrompt by vm.updatePrompt.collectAsState()
    val updateStatus by UpdateHub.status.collectAsState()
    val readyStrings = ReadyStrings(
        stringResource(R.string.update_ready_with_notes),
        stringResource(R.string.update_ready_no_notes),
    )
    val banner = bannerText(updateStatus.state, updateStatus.latest, voice.state, BuildConfig.VERSION_CODE, readyStrings)
    val route = routeOf(loaded = loaded, paired = pairing != null, settingsOpen = settingsOpen, standOn = standOn)

    val lifecycle = LocalLifecycleOwner.current.lifecycle
    LaunchedEffect(confirm, voice.state, standOn) {
        if (confirm != null) context.showUpdatePrompt(lifecycle, voice, standOn)
    }
    LaunchedEffect(standOn, window) {
        window?.let { applyWindowSpec(it, windowSpec(standOn)) }
    }
    DisposableEffect(window) {
        onDispose { window?.let { applyWindowSpec(it, windowSpec(false)) } }
    }
    BackHandler(enabled = standOn) { vm.standExit() }
    DisposableEffect(lifecycle, pairing) {
        val observer = LifecycleEventObserver { _, event ->
            when (event) {
                Lifecycle.Event.ON_RESUME -> {
                    VoiceHub.appResumed = true
                    vm.openListening(ask = false)
                    context.showUpdatePrompt(lifecycle, vm.voice.value, standOn)
                    vm.continuePendingInstall()
                }
                Lifecycle.Event.ON_START -> vm.foregrounded()
                Lifecycle.Event.ON_PAUSE -> VoiceHub.appResumed = false
                Lifecycle.Event.ON_STOP -> vm.backgrounded()
                else -> Unit
            }
        }
        lifecycle.addObserver(observer)
        onDispose {
            lifecycle.removeObserver(observer)
        }
    }

    if (route != Route.Loading) {
        LaunchedEffect(appSettings.themeMode) {
            AppCompatDelegate.setDefaultNightMode(appSettings.themeMode.nightMode)
        }
    }
    when (route) {
        Route.Loading -> Unit
        Route.Pair -> PairScreen(
            error = pairError,
            onPair = { server, code -> vm.pair(server, code) },
            onQr = vm::pairWithQrImage,
        )
        Route.Shell, Route.Settings, Route.Stand -> Box(Modifier.fillMaxSize()) {
            PhoneWebScreen(
                pairing = pairing!!,
                voice = voice,
                voiceError = voiceError,
                spokenDetail = voiceSettings.spokenDetail,
                sendAfterS = voiceSettings.sendAfterS,
                listensInBackground = effectiveWakeOn(voiceSettings.wakeWordEnabled, standOn) &&
                    effectiveScope(voiceSettings.listenScope, standOn) == ListenScope.Always,
                themeMode = appSettings.themeMode,
                onTranscript = vm::closeSettings,
                onMic = vm::micTap,
                onSettings = vm::openSettings,
                chromeVisible = chromeVisible(route),
                standOn = standOn,
                onStandExit = vm::standExit,
                onStand = vm::standButton,
                wakeMode = wakeMode,
                onWakeAction = { action ->
                    when (action) {
                        WakeAction.Pause10 -> vm.pauseWake(10)
                        WakeAction.Pause60 -> vm.pauseWake(60)
                        WakeAction.Resume -> vm.resumeWake()
                        WakeAction.TurnOff -> vm.setWakeEnabled(false)
                        WakeAction.TurnOn -> vm.setWakeEnabled(true)
                    }
                },
            )
            if (chromeVisible(route)) banner?.let { text ->
                UpdateBanner(
                    text = text,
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
                MobileDataDialog(
                    onUseMobileData = { vm.tapMobileAnswer(true) },
                    onNotNow = { vm.tapMobileAnswer(false) },
                )
            }
            if (route == Route.Settings) {
                BackHandler { vm.closeSettings() }
                Surface(modifier = Modifier.fillMaxSize()) {
                    SettingsScreen(
                        settings = voiceSettings,
                        appSettings = appSettings,
                        server = pairing?.server.orEmpty(),
                        token = pairing?.token,
                        onSave = vm::saveVoiceSettings,
                        onSaveApp = vm::saveAppSettings,
                        onForget = { vm.closeSettings(); vm.forget() },
                        onBack = vm::closeSettings,
                        onCheckUpdates = vm::checkUpdates,
                        onInstallUpdate = vm::installUpdate,
                    )
                }
            }
        }
    }
}
