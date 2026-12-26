package dev.utubot.phone.voice

import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import androidx.core.content.ContextCompat

/** Whether the app may keep the microphone open for the wake word. */
fun microphoneGranted(context: Context): Boolean =
    ContextCompat.checkSelfPermission(context, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED

/** The scope listening runs with: the stand forces "only on screen" while it is on, else the setting. */
fun effectiveScope(setting: ListenScope, standOn: Boolean): ListenScope =
    if (standOn) ListenScope.ForegroundOnly else setting

/** The wake word the app decides on: on while the stand is on, whatever the setting says; else the setting. */
fun effectiveWakeOn(settingOn: Boolean, standOn: Boolean): Boolean = settingOn || standOn

/** The pure rule for when the voice service should be started by the app. */
object ListeningLauncher {
    fun shouldStart(
        paired: Boolean,
        wakeEnabled: Boolean,
        micGranted: Boolean,
        alreadyRunning: Boolean,
        appVisible: Boolean,
        scope: ListenScope,
    ): Boolean = paired && wakeEnabled && micGranted && !alreadyRunning && mayRun(scope, appVisible)

    /** True when a running service has to give the wake word up: it listens only on screen and the app left it. */
    fun shouldStop(running: Boolean, appVisible: Boolean, scope: ListenScope): Boolean =
        running && scope == ListenScope.ForegroundOnly && !appVisible

    /** True while the service may listen: with the scope "always" at any time, otherwise only with the app on screen. */
    fun mayRun(scope: ListenScope, appVisible: Boolean): Boolean = scope == ListenScope.Always || appVisible
}

/** The voice service as the app sees it: whether it runs, how to start it, how to wake a sleeping one, and how to end the wake word. */
interface VoiceControl {
    val running: Boolean
    fun start()

    /** The service runs but sleeps: it listens again, with the idle time starting from now. */
    fun wake()

    fun stopWakeWord()

    /** The app is on screen again: a stop the hide armed for a capture that still runs is called off. */
    fun keepWakeWord()
}

/** Starts and stops listening from the app's state; the service itself ignores a second start. */
class ListeningController(private val voice: VoiceControl) {
    /** Starts listening when the app opens or the permission comes; never starts a second time. A running service whose stop the
     *  hide armed is called off, so the wake word lives on while the app is on screen. A service that sleeps is woken instead of
     *  started, because a second start would leave it asleep. */
    fun sync(
        paired: Boolean,
        wakeEnabled: Boolean,
        micGranted: Boolean,
        appVisible: Boolean,
        scope: ListenScope,
        sleeping: Boolean = false,
    ) {
        if (sleeping && paired && wakeEnabled && micGranted) {
            voice.wake()
            return
        }
        if (ListeningLauncher.shouldStart(paired, wakeEnabled, micGranted, voice.running, appVisible, scope)) {
            voice.start()
        } else if (appVisible && voice.running) {
            voice.keepWakeWord()
        }
    }

    /** Turning the wake word on starts listening at once; off stops it (after a capture the user started, if one runs). */
    fun wakeToggled(wakeEnabled: Boolean, paired: Boolean, micGranted: Boolean) {
        when {
            !wakeEnabled -> if (voice.running) voice.stopWakeWord()
            paired && micGranted -> voice.start()
        }
    }

    /** The app left the screen: with the scope "only on screen" the wake word stops, through the same stop that lets a capture finish. */
    fun hidden(appVisible: Boolean, scope: ListenScope) {
        if (ListeningLauncher.shouldStop(voice.running, appVisible, scope)) voice.stopWakeWord()
    }
}

/** The real service, started and stopped through [VoiceService]. */
class ServiceVoiceControl(private val context: Context) : VoiceControl {
    override val running: Boolean get() = VoiceHub.serviceRunning || VoiceHub.startSent
    override fun start() {
        if (VoiceHub.startSent || VoiceHub.serviceRunning) return
        VoiceHub.startSent = true
        if (!VoiceService.start(context)) VoiceHub.startSent = false
    }
    override fun wake() {
        VoiceService.wake(context)
    }
    override fun stopWakeWord() {
        VoiceService.wakeOff(context)
    }
    override fun keepWakeWord() {
        VoiceService.keepWakeWord(context)
    }
}
