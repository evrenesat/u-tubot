package dev.utubot.phone.voice

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.media.AudioManager
import android.os.Handler
import android.os.Looper
import android.content.pm.ApplicationInfo
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import androidx.core.app.NotificationCompat
import androidx.core.content.pm.PackageInfoCompat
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
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.collect
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.launch
import java.io.File
import java.util.Locale

private const val CHANNEL_ID = "voice"

/** A capture the user started (by tap or wake word) and that the service must keep alive until it ends. */
fun isCapture(state: VoiceState): Boolean =
    state == VoiceState.Recording || state == VoiceState.Draft || state == VoiceState.Transcribing || state == VoiceState.Asking
private const val NOTIFICATION_ID = 1

/** The voice notification's open PendingIntent request code; the update notifications use their own (see UpdateNotifier). */
const val VOICE_OPEN_REQUEST = 0

/** Foreground service that keeps the microphone open for the wake word and runs the voice loop. */
class VoiceService : Service() {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
    private var loop: VoiceLoop? = null
    @Volatile private var capture: FrameCapture? = null
    private var micControl: MicPauseControl? = null
    private var recordingWatch: OtherAppRecording? = null
    private var recordingRegistration: GuardedRegistration? = null
    private val pauses = PauseLedger()
    @Volatile private var signalSeen = false
    @Volatile private var voiceLogSender: VoiceLogSender? = null
    @Volatile private var detector: OpenWakeWordDetector? = null
    private var counts: WakeCountStore? = null
    private var cue: AndroidCue? = null
    private var starting: Job? = null
    private var messageJob: Job? = null
    @Volatile private var settings = VoiceSettings()
    @Volatile private var stopWhenIdle = false
    @Volatile private var reopenWhenIdle = false
    private val sessionJobs = mutableListOf<Job>()
    private val machine = ListeningMachine(
        open = { reason, generation -> starting = scope.launch { open(reason, generation) } },
        close = { release() },
    )

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        when (intent?.action) {
            ACTION_STOP -> shutdown()
            ACTION_WAKE_OFF -> if (captureRunning()) stopWhenIdle = true else shutdown()
            ACTION_TAP -> {
                begin("tap")
                scope.launch {
                    starting?.join()
                    loop?.tap()
                }
            }
            else -> begin("app")
        }
        return START_STICKY
    }

    override fun onTaskRemoved(rootIntent: Intent?) {
        super.onTaskRemoved(rootIntent)
        scope.launch {
            val wake = VoiceSettingsStore(this@VoiceService).settings.first().wakeWordEnabled
            if (wake && microphoneGranted(this@VoiceService)) start(this@VoiceService)
        }
    }

    private fun captureRunning(): Boolean = loop?.state?.value?.state?.let(::isCapture) == true

    private fun begin(reason: String) {
        try {
            val notification = notification()
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                startForeground(NOTIFICATION_ID, notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE)
            } else {
                startForeground(NOTIFICATION_ID, notification)
            }
        } catch (e: Exception) {
            VoiceLog.failed("Voice service not started in the foreground", e)
            stopSelf()
            return
        }
        stopWhenIdle = false
        if (machine.current != ListenState.Stopped) {
            machine.requestStart(reason)
            if (reason != "tap") wakeOn()
            return
        }
        if (!microphoneGranted(this)) {
            if (reason == "tap") VoiceHub.fail("Allow the microphone for u·tubot to use the voice.")
            shutdown()
            return
        }
        VoiceHub.serviceRunning = true
        VoiceHub.startSent = false
        machine.requestStart(reason)
    }

    private suspend fun open(reason: String, generation: Int) {
        fun current() = machine.isOpening(generation)
        VoiceHub.fail(null)
        val tapped = reason == "tap"
        val pairing = PairingStore(this).pairing.first()
        if (!current()) return
        val server = pairing?.let { UtubotApi.parseBaseUrl(it.server) }
        if (pairing == null || server == null) {
            if (tapped) VoiceHub.fail("Pair this phone first.")
            shutdown()
            return
        }
        val store = VoiceSettingsStore(this)
        settings = store.settings.first()
        if (!current()) return
        store.dropLegacyKey()
        if (!tapped && !settings.wakeWordEnabled) {
            shutdown()
            return
        }
        val levels = WakeMeter()
        val loaded = if (settings.wakeWordConfigured) {
            runCatching { loadWakeDetector(this, settings.sensitivity) }
                .onSuccess { VoiceLog.i("Wake word \"${it.meta.phrase}\" ${it.meta.version} loaded, window ${it.meta.inputShape}") }
                .onFailure {
                    VoiceLog.w("Wake word start failed", it)
                    VoiceHub.fail("Wake word off: ${wakeWordErrorText(it)}")
                }
                .getOrNull()
                ?.also { it.meter = levels }
        } else {
            null
        }
        val mic = synchronized(this) {
            if (!current()) {
                loaded?.close()
                return
            }
            startLocked(server, pairing.token, store, levels, loaded, reason, generation)
        }
        if (mic == null) {
            shutdown()
            return
        }
        if (!machine.opened(generation, reason)) return
        if (mic.honoured != mic.requested) {
            runCatching { store.saveMicSource(mic.honoured) }.onFailure { VoiceLog.failed("micSource not reset", it) }
        }
    }

    /** Everything an open creates, in one step with no suspension: [release] takes the same lock, so a stale open creates nothing. */
    @Synchronized
    private fun startLocked(
        server: okhttp3.HttpUrl,
        token: String,
        store: VoiceSettingsStore,
        levels: WakeMeter,
        loaded: OpenWakeWordDetector?,
        reason: String,
        generation: Int,
    ): FrameCapture? {
        detector = loaded
        VoiceHub.meter = levels
        VoiceHub.detector = detector
        applyVoiceSettings(detector, settings)
        session {
            store.settings.collect {
                settings = it
                applyVoiceSettings(detector, it)
            }
        }
        session {
            store.settings.collect { releaseWatch(it.releaseMicForOtherApps) }
        }
        voiceLogSender = VoiceLogSender(VoiceLogBuffer.shared, { UtubotApi(server, token) }, { packageManager.getPackageInfo(packageName, 0).versionName.orEmpty() })
        val speaker = TtsHolder.get(this)
        val cue = AndroidCue(this).also { this.cue = it }
        val voice = VoiceLoop(
            scope = scope,
            api = UtubotApi(server, token),
            wake = detector,
            speaker = speaker,
            cue = cue,
            maxRecordS = { settings.maxRecordS },
            promptTimeoutS = { settings.promptTimeoutS },
            language = Locale.getDefault().language,
            onTranscript = VoiceHub::transcribed,
            onError = { message -> VoiceHub.fail(message); notifyMessage(message) },
            onStopPlayback = { VoiceHub.stopPage?.invoke() },
            onPlaybackStuck = { VoiceHub.playback.reset() },
            wakePhrase = detector?.meta?.phrase.orEmpty(),
            onTriggerAudio = triggerClipSink(),
            onDuck = { VoiceHub.duckPage?.invoke(it) },
            log = { VoiceLog.i(it) },
            onVoiceLogTrigger = { sendVoiceLog(it) },
        )
        loop = voice
        VoiceHub.loop = voice
        getSystemService(NotificationManager::class.java).notify(NOTIFICATION_ID, notification())
        session {
            var previous = VoiceState.Idle
            voice.state.collect { status ->
                if (loop !== voice) return@collect
                VoiceHub.publish(status)
                val captureEnded = isCapture(previous) && !isCapture(status.state)
                machine.loop(capturing = status.state == VoiceState.Recording, reason = status.state.name.lowercase())
                previous = status.state
                when {
                    !captureEnded -> Unit
                    stopWhenIdle || !settings.wakeWordEnabled -> shutdown()
                    reopenWhenIdle -> reopen()
                }
            }
        }
        session { voice.level.collect { VoiceHub.setLevel(it) } }
        val countStore = PrefsWakeCountStore(this).also { counts = it }
        session { keepCounts(voice, countStore) }
        session { logLevels(levels) }
        session { uploadCounts(countStore, UtubotApi(server, token)) }
        val mic: FrameCapture
        try {
            mic = FrameCapture(settings.micSource, deviceMicOpener(this)).also { capture = it }
            mic.start({ frame -> if (!signalSeen && frame.any { it.toInt() != 0 }) signalSeen = true; levels.frame(frame); voice.onFrame(frame) }, { message -> VoiceHub.fail(message); shutdown() })
        } catch (e: Exception) {
            VoiceHub.fail(errorLine(e))
            sendVoiceLog(VoiceLogTrigger.MicOpenFailed)
            return null
        }
        voice.start()
        if (VoiceHub.playback.playing()) voice.playbackStarted()
        releaseWatch(settings.releaseMicForOtherApps)
        session { selfCheck(mic) }
        return mic
    }

    /** Starts or stops the microphone release for other apps; with the setting off no callback, control or pause exists. */
    @Synchronized
    private fun releaseWatch(on: Boolean) {
        VoiceHub.setReleaseEnabled(on)
        if (!on) {
            recordingRegistration?.stop()
            recordingRegistration = null
            recordingWatch?.stop()
            recordingWatch = null
            micControl?.stop()
            micControl = null
            return
        }
        val capture = capture ?: return
        if (recordingWatch != null) return
        val control = MicPauseControl(scope, capture, VoiceHub.paused) { paused ->
            if (paused) pauses.record()
            machine.paused(paused, if (paused) "page or other app" else "released")
            if (paused) loop?.pause() else loop?.resume()
        }.also { it.onResumeFailed = { sendVoiceLog(VoiceLogTrigger.ResumeFailed) } }
        micControl = control
        control.start()
        val policy = MicPausePolicy(enabled = true)
        val manager = getSystemService(AudioManager::class.java)
        val recording = OtherAppRecording(
            scope,
            { VoiceHub.releaseEnabled },
            { capture.ownSessionIds() },
            policy,
            { System.currentTimeMillis() },
            { VoiceHub.pause(PAUSE_REASON_OTHER_APP) },
            { VoiceHub.resume(PAUSE_REASON_OTHER_APP) },
        )
        recordingWatch = recording
        recordingRegistration = GuardedRegistration(
            register = { manager.registerAudioRecordingCallback(recording, Handler(Looper.getMainLooper())) },
            unregister = { manager.unregisterAudioRecordingCallback(recording) },
        ).also { it.start() }
    }

    private suspend fun selfCheck(mic: FrameCapture) {
        delay(SELF_CHECK_DELAY_MS)
        val live = FrameCapture.liveCount()
        val line = "captures live=$live loops=${VoiceLoop.aliveCount()} pausesLast60s=${pauses.countSince(SELF_CHECK_WINDOW_MS)} rms>0=$signalSeen"
        if (live == 1) VoiceLog.i("selfcheck OK: $line") else VoiceLog.w("selfcheck FAIL: $line")
    }

    /** The voice log to the server for a trigger, at most once per window; a failed upload is logged and left for the next trigger. */
    private fun sendVoiceLog(trigger: VoiceLogTrigger) {
        val sender = voiceLogSender ?: return
        scope.launch {
            runCatching { sender.sendFor(trigger) }
                .onSuccess { if (it) VoiceLog.i("voice log sent for ${trigger.name}") }
                .onFailure { VoiceLog.failed("Voice log not sent", it) }
        }
    }

    /** Debug builds keep the audio before each trigger on the phone; release builds keep none. */
    private fun triggerClipSink(): ((ShortArray) -> Unit)? {
        if (applicationInfo.flags and ApplicationInfo.FLAG_DEBUGGABLE == 0) return null
        val clips = TriggerClipStore(File(filesDir, "trigger-clips"))
        return { samples -> scope.launch(Dispatchers.IO) { runCatching { clips.save(samples, System.currentTimeMillis()) } } }
    }

    private suspend fun keepCounts(voice: VoiceLoop, store: WakeCountStore) {
        while (true) {
            delay(COUNT_INTERVAL_MS)
            val d = detector
            store.add(voice.stats.drain(d?.overruns ?: 0))
            if (d != null) VoiceLog.i("wake: ${d.chunks} chunks, slowest ${d.slowestChunkMs} ms, ${d.overruns} over ${CHUNK_BUDGET_MS} ms")
        }
    }

    private suspend fun logLevels(levels: WakeMeter) {
        while (true) {
            delay(LEVEL_LOG_INTERVAL_MS)
            if (detector == null) continue
            val source = capture?.honoured ?: settings.micSource
            VoiceLog.i(levelsLogLine(levels.logWindow(), detector?.gain ?: settings.inputGain, source))
            VoiceLog.i("captures: ${FrameCapture.liveCount()} live, state ${machine.current.name}")
        }
    }

    private suspend fun uploadCounts(store: WakeCountStore, api: UtubotApi) {
        val reporter = WakeReporter(store, api, ::reportContext)
        while (true) {
            runCatching { reporter.flush() }.onFailure { VoiceLog.failed("Wake report not sent", it) }
            delay(REPORT_INTERVAL_MS)
        }
    }

    /** A running service whose loop is not listening for the wake word (a tap started it, wake was off) reopens it; a capture defers that. */
    private fun wakeOn() {
        scope.launch {
            if (!VoiceSettingsStore(this@VoiceService).settings.first().wakeWordEnabled) return@launch
            when (wakeOnAction(machine.current, detector != null, captureRunning())) {
                WakeAction.Nothing -> Unit
                WakeAction.Defer -> reopenWhenIdle = true
                WakeAction.Reopen -> reopen()
            }
        }
    }

    /** Closes the running loop and asks the machine to open it again: one close, one open. */
    private fun reopen() {
        reopenWhenIdle = false
        machine.requestStop("reopen wake word")
        machine.requestStart("wake word on")
    }

    private fun reportContext(): ReportContext {
        val info = packageManager.getPackageInfo(packageName, 0)
        val meta = detector?.meta
        return ReportContext(
            appVersion = info.versionName.orEmpty(),
            appCode = PackageInfoCompat.getLongVersionCode(info).toInt(),
            deviceModel = Build.MODEL,
            sdk = Build.VERSION.SDK_INT,
            phrase = meta?.phrase.orEmpty(),
            modelVersion = meta?.version.orEmpty(),
            sensitivity = settings.sensitivity.name,
        )
    }

    private fun shutdown() {
        machine.requestStop("shutdown")
        starting = null
        stopWhenIdle = false
        reopenWhenIdle = false
        VoiceHub.serviceRunning = false
        VoiceHub.startSent = false
        VoiceHub.publish(VoiceStatus())
        stopForeground(STOP_FOREGROUND_REMOVE)
        stopSelf()
    }

    /** Runs a job that lives as long as one loop; [release] cancels it. */
    @Synchronized
    private fun session(block: suspend CoroutineScope.() -> Unit) {
        sessionJobs += scope.launch(block = block)
    }

    /** Drops the loop, the microphone and the detector; the service keeps running (a reopen starts them again). */
    @Synchronized
    private fun release() {
        starting?.cancel()
        starting = null
        sessionJobs.forEach { it.cancel() }
        sessionJobs.clear()
        val old = loop
        loop = null
        old?.let { voice -> counts?.add(voice.stats.drain(detector?.overruns ?: 0)) }
        counts = null
        old?.stop()
        VoiceHub.loop = null
        VoiceHub.meter = null
        releaseWatch(false)
        signalSeen = false
        capture?.stop()
        capture = null
        VoiceHub.detector = null
        detector?.close()
        detector = null
        cue?.release()
        cue = null
    }

    override fun onDestroy() {
        if (loop != null) shutdown()
        scope.cancel()
        super.onDestroy()
    }

    /** Shows a voice message in the notification for at least [MESSAGE_HOLD_MS], then goes back to the usual text. */
    private fun notifyMessage(message: String) {
        messageJob?.cancel()
        val manager = getSystemService(NotificationManager::class.java)
        manager.notify(NOTIFICATION_ID, notification(message))
        messageJob = scope.launch {
            delay(MESSAGE_HOLD_MS)
            manager.notify(NOTIFICATION_ID, notification())
        }
    }

    private fun notification(message: String? = null): Notification {
        val manager = getSystemService(NotificationManager::class.java)
        manager.createNotificationChannel(NotificationChannel(CHANNEL_ID, "Voice", NotificationManager.IMPORTANCE_LOW))
        val open = PendingIntent.getActivity(this, VOICE_OPEN_REQUEST, Intent(this, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE)
        val stop = PendingIntent.getService(this, 1, intent(this, ACTION_STOP), PendingIntent.FLAG_IMMUTABLE)
        return NotificationCompat.Builder(this, CHANNEL_ID)
            .setContentTitle("u·tubot voice is ready")
            .setContentText(message ?: detector?.meta?.phrase?.let { "Say $it or tap the mic" } ?: "Tap the mic to ask")
            .setSmallIcon(android.R.drawable.ic_btn_speak_now)
            .setContentIntent(open)
            .addAction(0, "Stop", stop)
            .setOngoing(true)
            .build()
    }

    companion object {
        private const val MESSAGE_HOLD_MS = 5_000L
        private const val COUNT_INTERVAL_MS = 60_000L
        private const val LEVEL_LOG_INTERVAL_MS = 5_000L
        private const val REPORT_INTERVAL_MS = 6 * 60 * 60 * 1000L
        private const val SELF_CHECK_DELAY_MS = 15_000L
        private const val SELF_CHECK_WINDOW_MS = 60_000L
        private const val ACTION_START = "dev.utubot.phone.voice.START"
        private const val ACTION_STOP = "dev.utubot.phone.voice.STOP"
        private const val ACTION_TAP = "dev.utubot.phone.voice.TAP"
        private const val ACTION_WAKE_OFF = "dev.utubot.phone.voice.WAKE_OFF"

        private fun intent(context: Context, action: String) =
            Intent(context, VoiceService::class.java).setAction(action)

        /** Android 12 and later may refuse a microphone service started from the background; the wake word then waits for the next app open. */
        fun start(context: Context): Boolean =
            runCatching { ContextCompat.startForegroundService(context, intent(context, ACTION_START)) }
                .onFailure { VoiceLog.failed("Wake word not started", it) }
                .isSuccess

        fun wakeOff(context: Context) {
            context.startService(intent(context, ACTION_WAKE_OFF))
        }
        fun tap(context: Context) = ContextCompat.startForegroundService(context, intent(context, ACTION_TAP))
    }
}
