package dev.utubot.phone.voice

import android.util.Log
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.media.AudioManager
import android.os.BatteryManager
import android.os.PowerManager
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.content.pm.ApplicationInfo
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import androidx.annotation.RequiresApi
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
    state == VoiceState.Recording || state == VoiceState.Transcribing
private const val NOTIFICATION_ID = 1

/** The voice notification's open PendingIntent request code; the update notifications use their own (see UpdateNotifier). */
const val VOICE_OPEN_REQUEST = 0

/** Foreground service that keeps the microphone open for the wake word and runs the voice loop. */
class VoiceService : Service() {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
    private var loop: VoiceLoop? = null
    @Volatile private var capture: FrameCapture? = null
    private var micControl: MicPauseControl? = null
    @Volatile private var retryJob: Job? = null
    @Volatile private var userPauseJob: Job? = null
    private var recordingWatch: OtherAppRecording? = null
    private var recordingRegistration: GuardedRegistration? = null
    private val pauses = PauseLedger()
    private val notifier = VoiceNotifier { message ->
        getSystemService(NotificationManager::class.java).notify(NOTIFICATION_ID, notification(message))
    }
    @Volatile private var signalSeen = false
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
        onState = { state, reason -> VoiceHub.listenChanged(state, reason) },
    )
    private val idle = ServiceIdle(
        scope = scope,
        pauses = VoiceHub.pausesHeld,
        inputs = {
            IdleInputs(
                captureRunning = captureRunning(),
                wakeEnabled = wakeRuns(),
                stopWhenIdle = stopWhenIdle,
                reopenWhenIdle = reopenWhenIdle,
                silenced = VoiceHub.silenced(),
            )
        },
        act = { action ->
            when (action) {
                IdleAction.Stay -> Unit
                IdleAction.Shutdown -> shutdown()
                IdleAction.Reopen -> reopen()
            }
        },
    )

    override fun onCreate() {
        super.onCreate()
        VoiceHub.micLog = { Log.i(LOG_TAG, it) }
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        checkStoredPauseEnd()
        val minutes = intent?.getIntExtra(EXTRA_PAUSE_MINUTES, (USER_PAUSE_MS / 60_000).toInt())
            ?: (USER_PAUSE_MS / 60_000).toInt()
        when (intent?.action) {
            ACTION_STOP -> shutdown()
            ACTION_WAKE_OFF -> if (captureRunning()) stopWhenIdle = true else shutdown()
            ACTION_WAKE_KEEP -> stopWhenIdle = false
            ACTION_PAUSE_USER -> pauseFor(minutes)
            ACTION_RESUME_USER -> scope.launch { endUserPause() }
            ACTION_WAKE -> {
                VoiceHub.setSleeping(false)
                begin("wake")
            }
            ACTION_TAP -> {
                VoiceHub.setSleeping(false)
                idle.tapStarted()
                begin("tap")
                scope.launch {
                    starting?.join()
                    loop?.tap()
                    idle.tapDelivered()
                }
            }
            else -> if (!VoiceHub.sleeping.value) begin("app")
        }
        return START_STICKY
    }

    override fun onTaskRemoved(rootIntent: Intent?) {
        super.onTaskRemoved(rootIntent)
        scope.launch {
            val stored = VoiceSettingsStore(this@VoiceService).settings.first()
            val keepListening = stored.wakeWordEnabled && stored.listenScope == ListenScope.Always
            if (keepListening && microphoneGranted(this@VoiceService)) start(this@VoiceService)
        }
    }

    private fun captureRunning(): Boolean = loop?.state?.value?.state?.let(::isCapture) == true

    /** The wake word this service listens for now: the stored setting, or the stand forcing it on while the stand is on. */
    private fun wakeRuns(): Boolean = effectiveWakeOn(settings.wakeWordEnabled, VoiceHub.standOn)

    private fun begin(reason: String) {
        try {
            notifier.begin {
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) foregroundMicrophone() else startForeground(NOTIFICATION_ID, notification())
            }
        } catch (e: Exception) {
            Log.w(LOG_TAG, "Voice service not started in the foreground: ${e.message}")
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

    @RequiresApi(Build.VERSION_CODES.R)
    private fun foregroundMicrophone() {
        startForeground(NOTIFICATION_ID, notification(), ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE)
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
        val pausedUntil = settings.wakePausedUntilMs
        if (pausedUntil > System.currentTimeMillis()) {
            holdUserPause(pausedUntil)
        } else if (pausedUntil != 0L) {
            store.savePausedUntil(0L)
        }
        store.dropLegacyKey()
        if (!tapped && !wakeRuns()) {
            shutdown()
            return
        }
        if (!ListeningLauncher.mayRun(settings.listenScope, VoiceHub.appVisible)) {
            shutdown()
            return
        }
        val levels = WakeMeter()
        val loaded = if (wakeRuns()) {
            runCatching { loadWakeDetector(this, settings.sensitivity) }
                .onSuccess { Log.i(LOG_TAG, "Wake word \"${it.meta.phrase}\" ${it.meta.version} loaded, window ${it.meta.inputShape}") }
                .onFailure {
                    Log.w(LOG_TAG, "Wake word start failed", it)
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
            runCatching { store.saveMicSource(mic.honoured) }.onFailure { Log.w(LOG_TAG, "micSource not reset: ${it.message}") }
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
        session { courtesy() }
        session { sleepTicker() }
        session { VoiceHub.mic.collect { notifier.post() } }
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
            onTranscript = { VoiceHub.transcribed(it) },
            onError = { message -> VoiceHub.fail(message); notifyMessage(message) },
            onStopPlayback = { VoiceHub.stopPage?.invoke() },
            onPlaybackStuck = { VoiceHub.playback.reset() },
            wakePhrase = detector?.meta?.phrase.orEmpty(),
            onTriggerAudio = triggerClipSink(),
            onDuck = { VoiceHub.duckPage?.invoke(it) },
            log = { Log.i(LOG_TAG, it) },
            isPaused = { VoiceHub.paused.value },
            pausedText = { VoiceHub.pausedText() },
            onRefused = { idle.tapRefused() },
            canAnswer = { VoiceHub.pageAttached },
            onsetMark = VoiceHub.onset,
        )
        loop = voice
        VoiceHub.loop = voice
        notifier.post()
        session {
            var previous = VoiceState.Idle
            voice.state.collect { status ->
                if (loop !== voice) return@collect
                VoiceHub.publish(status)
                val captureEnded = isCapture(previous) && !isCapture(status.state)
                machine.loop(capturing = status.state == VoiceState.Recording, reason = status.state.name.lowercase())
                previous = status.state
                if (captureEnded) idle.settle()
            }
        }
        idle.attach(::session)
        session { voice.level.collect { VoiceHub.setLevel(it) } }
        val countStore = PrefsWakeCountStore(this).also { counts = it }
        session { keepCounts(voice, countStore) }
        session { logLevels(levels) }
        session { uploadCounts(countStore, UtubotApi(server, token)) }
        val mic: FrameCapture
        try {
            mic = FrameCapture(settings.micSource, deviceMicOpener(this)).also { capture = it }
            val watch = SilenceWatch()
            val silenceChecked = settings.micSource != MicSource.Injected
            mic.start({ frame ->
                if (!signalSeen && frame.any { it.toInt() != 0 }) signalSeen = true
                if (silenceChecked && !VoiceHub.paused.value) onSilence(watch.frame(allZero(frame), System.currentTimeMillis()), watch)
                levels.frame(frame)
                voice.onFrame(frame)
            }, { message -> VoiceHub.fail(message); shutdown() })
        } catch (e: Exception) {
            VoiceHub.fail(errorLine(e))
            return null
        }
        voice.start()
        if (VoiceHub.playback.playing()) voice.playbackStarted()
        releaseWatch(settings.releaseMicForOtherApps)
        micControl?.stop()
        val control = MicPauseControl(scope, mic, VoiceHub.paused) { paused ->
            if (paused) pauses.record()
            machine.paused(paused, if (paused) "page or other app" else "released")
            if (paused) loop?.pause() else loop?.resume()
        }
        micControl = control
        control.start()
        session { selfCheck(mic) }
        return mic
    }

    /** A live capture that delivers only zeros for [SILENCE_WINDOW_MS] is taken by another app: release it and retry with back-off. */
    private fun onSilence(event: SilenceEvent, watch: SilenceWatch) {
        when (event) {
            SilenceEvent.None -> Unit
            SilenceEvent.Silenced -> {
                Log.i(LOG_TAG, "mic silent ${SILENCE_WINDOW_MS / 1000}s -> released")
                VoiceHub.silentChanged(true, "silent")
                VoiceHub.pause(PAUSE_REASON_SILENT)
                val retry = watch.retryDelayMs()
                val message = "Microphone in use by another app. Retrying in ${retry / 1000} s."
                VoiceHub.fail(message)
                notifyMessage(message)
                scheduleRetry(retry)
            }
            SilenceEvent.Recovered -> {
                Log.i(LOG_TAG, "mic retry ok")
                VoiceHub.silentChanged(false, "retry ok")
                VoiceHub.fail(null)
                scope.launch { idle.settle() }
            }
        }
    }

    private fun scheduleRetry(delayMs: Long) {
        retryJob?.cancel()
        retryJob = scope.launch {
            delay(delayMs)
            Log.i(LOG_TAG, "mic retry")
            VoiceHub.resume(PAUSE_REASON_SILENT)
        }
    }

    /** Releases the microphone while in a call, or with the screen off and no wake word listening; the release ends when neither holds. */
    private suspend fun courtesy() {
        val audio = getSystemService(AudioManager::class.java)
        val power = getSystemService(PowerManager::class.java)
        while (true) {
            if (releaseForCourtesy(isCallMode(audio.mode), power.isInteractive, wakeRuns())) {
                VoiceHub.pause(PAUSE_REASON_COURTESY)
            } else {
                VoiceHub.resume(PAUSE_REASON_COURTESY)
            }
            delay(COURTESY_POLL_MS)
        }
    }

    /** Counts the idle time of the service once a minute, so a phone left alone closes the microphone and the wake word. */
    private suspend fun sleepTicker() {
        val battery = getSystemService(BatteryManager::class.java)
        val watch = SleepWatch(
            settings = { settings },
            clock = SystemClock::elapsedRealtime,
            busy = { captureRunning() || VoiceHub.playback.playing() },
            appResumed = { VoiceHub.appResumed },
            charging = { battery.isCharging },
            onPhase = ::sleepPhaseChanged,
        )
        while (true) {
            delay(SLEEP_TICK_MS)
            watch.tick()
        }
    }

    /** The last minute of idle warns in the notification; sleep closes the microphone and keeps the service in the foreground. */
    private fun sleepPhaseChanged(phase: SleepPhase) {
        when (phase) {
            // A use ended the warning: the usual text returns (the watch reports a phase only when it changes).
            SleepPhase.Active -> notifier.post()
            SleepPhase.Warning -> notifyMessage(SLEEP_WARNING_TEXT, SLEEP_WARNING_MS)
            SleepPhase.Sleeping -> {
                VoiceHub.setSleeping(true)
                machine.requestStop("sleep")
                notifier.post()
            }
        }
    }

    /** The notification's and Settings' pause: the microphone stays released for [minutes], then listening resumes by itself. */
    private fun pauseFor(minutes: Int) {
        if (loop == null) return
        val until = System.currentTimeMillis() + minutes * 60_000L
        holdUserPause(until)
    }

    /** Holds the owner's pause until [until] on the wall clock; the stored end lets it survive a service restart. */
    private fun holdUserPause(until: Long) {
        VoiceHub.pause(PAUSE_REASON_USER)
        userPauseJob?.cancel()
        userPauseJob = scope.launch {
            runCatching { VoiceSettingsStore(this@VoiceService).savePausedUntil(until) }
                .onFailure { Log.w(LOG_TAG, "Pause end not saved: ${it.message}") }
            while (true) {
                val remaining = remainingPauseMs(until, System.currentTimeMillis())
                if (remaining <= 0L) break
                delay(minOf(remaining, USER_PAUSE_SLICE_MS))
            }
            endUserPause()
        }
    }

    /** Ends the owner's pause now: resumes listening, clears the stored end and cancels the waiting job. */
    private suspend fun endUserPause() {
        VoiceHub.resume(PAUSE_REASON_USER)
        runCatching { VoiceSettingsStore(this@VoiceService).savePausedUntil(0L) }
            .onFailure { Log.w(LOG_TAG, "Pause end not cleared: ${it.message}") }
        userPauseJob?.cancel()
        userPauseJob = null
    }

    /** A stored pause whose time has passed is ended at the next service command. */
    private fun checkStoredPauseEnd() {
        scope.launch {
            val until = VoiceSettingsStore(this@VoiceService).settings.first().wakePausedUntilMs
            if (until != 0L && until <= System.currentTimeMillis()) endUserPause()
        }
    }

    /** Starts or stops the watch of other apps' recordings; with the setting off no callback exists. */
    @Synchronized
    private fun releaseWatch(on: Boolean) {
        VoiceHub.setReleaseEnabled(on)
        if (!on) {
            recordingRegistration?.stop()
            recordingRegistration = null
            recordingWatch?.stop()
            recordingWatch = null
            return
        }
        if (recordingWatch != null) return
        val capture = capture ?: return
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
            playing = { VoiceHub.playback.playing() },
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
        if (live == 1) Log.i(LOG_TAG, "selfcheck OK: $line") else Log.w(LOG_TAG, "selfcheck FAIL: $line")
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
            if (d != null) Log.i(LOG_TAG, "wake: ${d.chunks} chunks, slowest ${d.slowestChunkMs} ms, ${d.overruns} over ${CHUNK_BUDGET_MS} ms")
        }
    }

    private suspend fun logLevels(levels: WakeMeter) {
        while (true) {
            delay(LEVEL_LOG_INTERVAL_MS)
            if (detector == null) continue
            val source = capture?.honoured ?: settings.micSource
            Log.i(LOG_TAG, levelsLogLine(levels.logWindow(), detector?.gain ?: settings.inputGain, source))
            Log.i(LOG_TAG, "captures: ${FrameCapture.liveCount()} live, state ${machine.current.name}")
        }
    }

    private suspend fun uploadCounts(store: WakeCountStore, api: UtubotApi) {
        val reporter = WakeReporter(store, api, ::reportContext)
        while (true) {
            runCatching { reporter.flush() }.onFailure { Log.w(LOG_TAG, "Wake report not sent: ${it.message}") }
            delay(REPORT_INTERVAL_MS)
        }
    }

    /** A running service whose loop is not listening for the wake word (a tap started it, wake was off) reopens it; a capture defers that. */
    private fun wakeOn() {
        scope.launch {
            val stored = VoiceSettingsStore(this@VoiceService).settings.first()
            if (!effectiveWakeOn(stored.wakeWordEnabled, VoiceHub.standOn)) return@launch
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
        VoiceHub.setSleeping(false)
        VoiceHub.serviceRunning = false
        VoiceHub.startSent = false
        VoiceHub.publish(VoiceStatus())
        notifier.shutdown { stopForeground(STOP_FOREGROUND_REMOVE) }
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
        micControl?.stop()
        micControl = null
        retryJob?.cancel()
        retryJob = null
        userPauseJob?.cancel()
        userPauseJob = null
        VoiceHub.clearServicePauses()
        VoiceHub.silentChanged(false, "released")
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

    /** Shows a voice message in the notification for [holdMs], then goes back to the usual text. */
    private fun notifyMessage(message: String, holdMs: Long = MESSAGE_HOLD_MS) {
        messageJob?.cancel()
        notifier.post(message)
        messageJob = scope.launch {
            delay(holdMs)
            notifier.post()
        }
    }

    private fun notification(message: String? = null): Notification {
        val manager = getSystemService(NotificationManager::class.java)
        manager.createNotificationChannel(NotificationChannel(CHANNEL_ID, "Voice", NotificationManager.IMPORTANCE_LOW))
        val text = if (VoiceHub.mic.value == MicStatus.Silent) SILENT_TEXT else (message ?: "Microphone: ${VoiceHub.mic.value.label}")
        val open = PendingIntent.getActivity(this, VOICE_OPEN_REQUEST, Intent(this, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE)
        val stop = PendingIntent.getService(this, 1, intent(this, ACTION_STOP), PendingIntent.FLAG_IMMUTABLE)
        if (VoiceHub.sleeping.value) {
            val wake = PendingIntent.getService(this, 3, intent(this, ACTION_WAKE), PendingIntent.FLAG_IMMUTABLE)
            return NotificationCompat.Builder(this, CHANNEL_ID)
                .setContentTitle("u·tubot is asleep")
                .setContentText(SLEEP_TEXT)
                .setSmallIcon(android.R.drawable.ic_btn_speak_now)
                .setContentIntent(open)
                .addAction(0, "Wake up", wake)
                .addAction(0, "Stop", stop)
                .setOngoing(true)
                .build()
        }
        val pause = PendingIntent.getService(this, 2, intent(this, ACTION_PAUSE_USER), PendingIntent.FLAG_IMMUTABLE)
        return NotificationCompat.Builder(this, CHANNEL_ID)
            .setContentTitle("u·tubot voice is ready")
            .setContentText(text)
            .setSubText(detector?.meta?.phrase?.let { "Say $it or tap the mic" } ?: "Tap the mic to ask")
            .setSmallIcon(android.R.drawable.ic_btn_speak_now)
            .setContentIntent(open)
            .addAction(0, "Pause 10 min", pause)
            .addAction(0, "Stop", stop)
            .setOngoing(true)
            .build()
    }

    companion object {
        private const val MESSAGE_HOLD_MS = 5_000L
        private const val SILENT_TEXT = "Microphone in use by another app"
        private const val SLEEP_TEXT = "Not listening. Tap Wake up."
        private const val SLEEP_WARNING_TEXT = "Sleeps in 1 minute. Open the app or ask something to stay awake."
        private const val SLEEP_TICK_MS = 60_000L
        private const val COUNT_INTERVAL_MS = 60_000L
        private const val LEVEL_LOG_INTERVAL_MS = 5_000L
        private const val REPORT_INTERVAL_MS = 6 * 60 * 60 * 1000L
        private const val SELF_CHECK_DELAY_MS = 15_000L
        private const val SELF_CHECK_WINDOW_MS = 60_000L
        private const val ACTION_START = "dev.utubot.phone.voice.START"
        private const val ACTION_STOP = "dev.utubot.phone.voice.STOP"
        private const val ACTION_TAP = "dev.utubot.phone.voice.TAP"
        private const val ACTION_WAKE_OFF = "dev.utubot.phone.voice.WAKE_OFF"
        private const val ACTION_WAKE_KEEP = "dev.utubot.phone.voice.WAKE_KEEP"
        private const val ACTION_WAKE = "dev.utubot.phone.voice.WAKE"
        private const val ACTION_PAUSE_USER = "dev.utubot.phone.voice.PAUSE_USER"
        private const val ACTION_RESUME_USER = "dev.utubot.phone.voice.RESUME_USER"
        private const val EXTRA_PAUSE_MINUTES = "minutes"
        private const val USER_PAUSE_SLICE_MS = 30_000L

        private fun intent(context: Context, action: String) =
            Intent(context, VoiceService::class.java).setAction(action)

        /** Android 12 and later may refuse a microphone service started from the background; the wake word then waits for the next app open. */
        fun start(context: Context): Boolean =
            runCatching { ContextCompat.startForegroundService(context, intent(context, ACTION_START)) }
                .onFailure { Log.w(LOG_TAG, "Wake word not started: ${it.message}") }
                .isSuccess

        fun wakeOff(context: Context) {
            context.startService(intent(context, ACTION_WAKE_OFF))
        }

        /** The Wake up action, from the notification's button or the Settings button while the service sleeps: the asleep service listens again, with the idle time starting from now. */
        fun wake(context: Context) {
            runCatching { context.startService(intent(context, ACTION_WAKE)) }
                .onFailure { Log.w(LOG_TAG, "Wake up not sent: ${it.message}") }
        }

        /** The app is on screen again: a stop the hide armed for a capture that still runs is called off, so the wake word lives on. */
        fun keepWakeWord(context: Context) {
            if (!VoiceHub.serviceRunning) return
            runCatching { context.startService(intent(context, ACTION_WAKE_KEEP)) }
                .onFailure { Log.w(LOG_TAG, "Wake word not kept: ${it.message}") }
        }

        fun tap(context: Context) = ContextCompat.startForegroundService(context, intent(context, ACTION_TAP))

        /** Pauses a running voice service for [minutes]; a service that is not running has nothing to pause. */
        fun pauseFor(context: Context, minutes: Int) {
            if (!VoiceHub.serviceRunning) return
            val pause = intent(context, ACTION_PAUSE_USER).putExtra(EXTRA_PAUSE_MINUTES, minutes)
            runCatching { context.startService(pause) }
                .onFailure { Log.w(LOG_TAG, "Pause not sent: ${it.message}") }
        }

        /** Ends the owner's pause now, from the notification or the app. */
        fun resumeNow(context: Context) {
            if (!VoiceHub.serviceRunning) return
            runCatching { context.startService(intent(context, ACTION_RESUME_USER)) }
                .onFailure { Log.w(LOG_TAG, "Resume not sent: ${it.message}") }
        }

        /** Pauses a running voice service for ten minutes; a service that is not running has nothing to pause. */
        fun pauseForTenMinutes(context: Context) = pauseFor(context, 10)
    }
}
