package dev.utubot.phone.voice

import android.util.Log
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.IBinder
import androidx.core.app.NotificationCompat
import androidx.core.content.ContextCompat
import dev.utubot.phone.MainActivity
import dev.utubot.phone.data.PairingStore
import dev.utubot.phone.net.UtubotApi
import dev.utubot.phone.state.errorLine
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.flow.collect
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.launch
import java.util.Locale

private const val CHANNEL_ID = "voice"
private const val NOTIFICATION_ID = 1

/** Foreground service that keeps the microphone open for the wake word and runs the voice loop. */
class VoiceService : Service() {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
    private var loop: VoiceLoop? = null
    private var capture: FrameCapture? = null
    private var detector: WakeWordDetector? = null
    private var cue: AndroidCue? = null
    private var starting: Job? = null
    @Volatile private var settings = VoiceSettings()

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        when (intent?.action) {
            ACTION_STOP -> shutdown()
            ACTION_TAP -> {
                begin()
                scope.launch {
                    starting?.join()
                    loop?.tap()
                }
            }
            else -> begin()
        }
        return START_STICKY
    }

    private fun begin() {
        if (starting != null) return
        startForeground(NOTIFICATION_ID, notification(), ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE)
        starting = scope.launch { open() }
    }

    private suspend fun open() {
        VoiceHub.fail(null)
        val pairing = PairingStore(this).pairing.first()
        val server = pairing?.let { UtubotApi.parseBaseUrl(it.server) }
        if (pairing == null || server == null) {
            VoiceHub.fail("Pair this phone first.")
            shutdown()
            return
        }
        val store = VoiceSettingsStore(this)
        settings = store.settings.first()
        scope.launch { store.settings.collect { settings = it } }
        detector = if (settings.wakeWordConfigured) {
            runCatching { WakeWordDetector.create(this, settings.porcupineAccessKey) }
                .onFailure {
                    Log.w(LOG_TAG, "Wake word start failed", it)
                    VoiceHub.fail("Wake word off: ${wakeWordErrorText(it)} Push to talk still works.")
                }
                .getOrNull()
        } else {
            null
        }
        val speaker = TtsHolder.get(this)
        val cue = AndroidCue(this).also { this.cue = it }
        val voice = VoiceLoop(
            scope = scope,
            api = UtubotApi(server, pairing.token),
            wake = detector,
            speaker = speaker,
            cue = cue,
            timeoutS = { settings.promptTimeoutS },
            language = Locale.getDefault().language,
            onTranscript = VoiceHub::transcribed,
            onError = VoiceHub::fail,
            onStopPlayback = { VoiceHub.stopPage?.invoke() },
            onPlaybackStuck = { VoiceHub.playback.reset() },
        )
        loop = voice
        VoiceHub.loop = voice
        scope.launch { voice.state.collect { VoiceHub.publish(it) } }
        scope.launch { voice.level.collect { VoiceHub.setLevel(it) } }
        try {
            val mic = FrameCapture().also { capture = it }
            mic.start({ frame -> voice.onFrame(frame) }, { message -> VoiceHub.fail(message); shutdown() })
        } catch (e: Exception) {
            VoiceHub.fail(errorLine(e))
            shutdown()
            return
        }
        voice.start()
        if (VoiceHub.playback.playing()) voice.playbackStarted()
    }

    private fun shutdown() {
        loop?.stop()
        loop = null
        VoiceHub.loop = null
        capture?.stop()
        capture = null
        detector?.release()
        detector = null
        cue?.release()
        cue = null
        starting = null
        VoiceHub.publish(VoiceStatus())
        stopForeground(STOP_FOREGROUND_REMOVE)
        stopSelf()
    }

    override fun onDestroy() {
        if (loop != null) shutdown()
        scope.cancel()
        super.onDestroy()
    }

    private fun notification(): Notification {
        val manager = getSystemService(NotificationManager::class.java)
        manager.createNotificationChannel(NotificationChannel(CHANNEL_ID, "Voice", NotificationManager.IMPORTANCE_LOW))
        val open = PendingIntent.getActivity(this, 0, Intent(this, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE)
        val stop = PendingIntent.getService(this, 1, intent(this, ACTION_STOP), PendingIntent.FLAG_IMMUTABLE)
        return NotificationCompat.Builder(this, CHANNEL_ID)
            .setContentTitle("u·tubot voice is ready")
            .setContentText(if (settings.wakeWordConfigured) "Say the wake word or tap the mic" else "Tap the mic to ask")
            .setSmallIcon(android.R.drawable.ic_btn_speak_now)
            .setContentIntent(open)
            .addAction(0, "Stop", stop)
            .setOngoing(true)
            .build()
    }

    companion object {
        private const val ACTION_START = "dev.utubot.phone.voice.START"
        private const val ACTION_STOP = "dev.utubot.phone.voice.STOP"
        private const val ACTION_TAP = "dev.utubot.phone.voice.TAP"

        private fun intent(context: Context, action: String) =
            Intent(context, VoiceService::class.java).setAction(action)

        fun start(context: Context) = ContextCompat.startForegroundService(context, intent(context, ACTION_START))
        fun stop(context: Context) = context.startService(intent(context, ACTION_STOP))
        fun tap(context: Context) = ContextCompat.startForegroundService(context, intent(context, ACTION_TAP))
    }
}
