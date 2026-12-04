package dev.utubot.phone.voice

import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import androidx.core.content.ContextCompat

/** Whether the app may keep the microphone open for the wake word. */
fun microphoneGranted(context: Context): Boolean =
    ContextCompat.checkSelfPermission(context, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED

/** The pure rule for when the voice service should be started by the app. */
object ListeningLauncher {
    fun shouldStart(paired: Boolean, wakeEnabled: Boolean, micGranted: Boolean, alreadyRunning: Boolean): Boolean =
        paired && wakeEnabled && micGranted && !alreadyRunning
}

/** The voice service as the app sees it: whether it runs, how to start it, and how to end the wake word. */
interface VoiceControl {
    val running: Boolean
    fun start()
    fun stopWakeWord()
}

/** Starts and stops listening from the app's state; the service itself ignores a second start. */
class ListeningController(private val voice: VoiceControl) {
    /** Starts listening when the app opens or the permission comes; never starts a second time. */
    fun sync(paired: Boolean, wakeEnabled: Boolean, micGranted: Boolean) {
        if (ListeningLauncher.shouldStart(paired, wakeEnabled, micGranted, voice.running)) voice.start()
    }

    /** Turning the wake word on starts listening at once; off stops it (after a capture the user started, if one runs). */
    fun wakeToggled(wakeEnabled: Boolean, paired: Boolean, micGranted: Boolean) {
        when {
            !wakeEnabled -> if (voice.running) voice.stopWakeWord()
            paired && micGranted -> voice.start()
        }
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
    override fun stopWakeWord() {
        VoiceService.wakeOff(context)
    }
}
