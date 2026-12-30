package dev.utubot.phone.voice

import dev.utubot.phone.net.Spoken
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.onSubscription

private const val ASK_BUFFER = 8

/** How long a transcript with no page to answer it waits for one that attaches; after that it is dropped. */
const val TRANSCRIPT_KEEP_MS = 10_000L

/** One voice error shown to the owner; every error is a new event with its own id, so a repeated message shows again. */
data class VoiceError(val id: Long, val message: String)

/** A finished question, the language it was heard in, and when its turn started. */
data class SpokenText(val text: String, val onset: Onset?, val language: String? = null)

/** The pauses the setting "release the microphone when another app records" controls (calls and the screen-off release included). */
private val SETTING_PAUSES = setOf(PAUSE_REASON_PAGE, PAUSE_REASON_OTHER_APP, PAUSE_REASON_COURTESY)

/** The pauses the voice service owns: they end with the service's capture, so a new capture starts unpaused. */
private val SERVICE_PAUSES = setOf(PAUSE_REASON_SILENT, PAUSE_REASON_COURTESY, PAUSE_REASON_USER)

/** Process-wide channel between the voice service and the screen. */
object VoiceHub {
    private val statusFlow = MutableStateFlow(VoiceStatus())
    private val levelFlow = MutableStateFlow(0)
    private val errorFlow = MutableStateFlow<VoiceError?>(null)
    private var errorCount = 0L
    private val pauseReasonsFlow = MutableStateFlow<Set<String>>(emptySet())
    private val transcriptFlow = MutableSharedFlow<SpokenText>(extraBufferCapacity = ASK_BUFFER)
    private var pendingTranscript: SpokenText? = null
    private var pendingTranscriptAtMs = 0L
    private val pauseReasons = linkedSetOf<String>()
    private val pausedFlow = MutableStateFlow(false)

    private fun publishPauses() {
        pausedFlow.value = pauseReasons.isNotEmpty()
        pauseReasonsFlow.value = pauseReasons.toSet()
    }

    /** True from the voice service's start until it stops (listening for the wake word, or a capture the user started). */
    @Volatile var serviceRunning = false

    /** Set by the app when it has sent the start to the voice service and it has not yet answered; a second app start waits for it. */
    @Volatile var startSent = false

    /** The running voice loop, while the voice service runs. */
    @Volatile var loop: VoiceLoop? = null

    /** Every sound the app makes goes through here, so the loop knows when it must not record. */
    val playback = PlaybackGate { playing ->
        loop?.let { if (playing) it.playbackStarted() else it.playbackEnded() }
    }

    /** The live input level while recording, a few times a second (kept out of [VoiceStatus] so the screen does not recompose for it). */
    val level: StateFlow<Int> = levelFlow.asStateFlow()

    /** The microphone and wake score counts while the voice service listens; the Settings line reads them. */
    @Volatile var meter: WakeMeter? = null

    /** The wake word detector while it is loaded and the voice service listens (null when the wake word is off or failed). */
    @Volatile var detector: OpenWakeWordDetector? = null

    /** Asks the page to stop everything it plays; set by the screen that holds the WebView. */
    @Volatile var stopPage: (() -> Unit)? = null

    /** Asks the page to duck (true) or restore (false) its audio volume; set by the screen that holds the WebView. */
    @Volatile var duckPage: ((Boolean) -> Unit)? = null

    /** True while the screen collects transcripts, so a page can answer a question; the voice loop records only then. */
    @Volatile var pageAttached = false

    /** True while the app is on screen; the scope "only on screen" reads it, and the service refuses to listen when it is false. */
    @Volatile var appVisible = false

    /** True while the stand is on: the app sets it and the service reads it, so the stand's wake word is not shut down by the setting. */
    @Volatile var standOn = false

    /** True while the app is resumed; the idle count of the service reads it, so an app on screen never sleeps. */
    @Volatile var appResumed = false

    /** The setting "release the microphone when another app records" (on by default); it gates the page's and the other apps' pauses. */
    @Volatile var releaseEnabled = true
        private set

    /** Turns the setting on or off; off drops the page's, other apps' and call or screen-off pauses; silence and the pause button stay. */
    @Synchronized
    fun setReleaseEnabled(on: Boolean) {
        releaseEnabled = on
        if (on) return
        pauseReasons.remove(PAUSE_REASON_PAGE)
        pauseReasons.remove(PAUSE_REASON_OTHER_APP)
        pauseReasons.remove(PAUSE_REASON_COURTESY)
        publishPauses()
        refreshMic("release off")
    }

    /** Where the microphone transitions go; the service sets it to the voice log, so the tests stay free of Android logging. */
    @Volatile var micLog: (String) -> Unit = {}

    private val micTracker = MicStatusTracker { micLog(it) }
    private val micFlow = MutableStateFlow(MicStatus.Off)
    private val sleepingFlow = MutableStateFlow(false)
    private var listenNow = ListenState.Stopped
    private var silentNow = false

    /** True while the microphone is given up: the page holds focus in a text field, another app records, it is silenced, in a call, or paused by the owner. */
    val paused: StateFlow<Boolean> = pausedFlow.asStateFlow()

    /** The microphone status the Settings screen, the main page and the notification show; each change is logged once. */
    val mic: StateFlow<MicStatus> = micFlow.asStateFlow()

    /** True from the moment the service slept until a wake; the notification and the service's own actions read it. */
    val sleeping: StateFlow<Boolean> = sleepingFlow.asStateFlow()

    /** Marks the service asleep or awake again; the microphone shows [MicStatus.Asleep] while it is asleep. */
    @Synchronized
    fun setSleeping(on: Boolean) {
        sleepingFlow.value = on
        refreshMic("sleep")
    }

    /** Gives the microphone up for [reason]; the loop rests in Idle until every reason is [resume]d. */
    @Synchronized
    fun pause(reason: String) {
        if (!releaseEnabled && reason in SETTING_PAUSES) return
        if (!pauseReasons.add(reason)) return
        publishPauses()
        refreshMic(reason)
    }

    @Synchronized
    fun resume(reason: String) {
        if (!pauseReasons.remove(reason)) return
        refreshMic("$reason ended")
        publishPauses()
    }

    /** The app left the screen: a text field cannot dictate any more, so its pause ends. */
    fun pageLeft() = resume(PAUSE_REASON_PAGE)

    @Synchronized
    fun isPaused(reason: String): Boolean = reason in pauseReasons

    @Synchronized
    fun silenced(): Boolean = silentNow

    /** What a tap is told while the microphone is given up: the recording does not start, and the status says why. */
    @Synchronized
    fun pausedText(): String = "Microphone ${micFlow.value.label}. Recording did not start."

    @Synchronized
    fun clearServicePauses() {
        if (!pauseReasons.removeAll(SERVICE_PAUSES)) return
        publishPauses()
        refreshMic("service stopped")
    }

    @Synchronized
    fun listenChanged(state: ListenState, reason: String) {
        listenNow = state
        refreshMic(reason)
    }

    @Synchronized
    fun silentChanged(on: Boolean, reason: String) {
        silentNow = on
        refreshMic(reason)
    }

    @Synchronized
    private fun refreshMic(reason: String) {
        micFlow.value = micTracker.update(micStatusOf(listenNow, silentNow, pauseReasons.toSet(), asleep = sleepingFlow.value), reason)
    }

    fun setLevel(value: Int) {
        levelFlow.value = value
    }

    val status: StateFlow<VoiceStatus> = statusFlow.asStateFlow()
    val error: StateFlow<VoiceError?> = errorFlow.asStateFlow()

    /** The pause reasons that hold the microphone now; the service decides on each change whether to stay up. */
    val pausesHeld: StateFlow<Set<String>> = pauseReasonsFlow.asStateFlow()
    /** The onset shared by the voice loop and the transcripts it emits. */
    val onset = OnsetMark()

    /** The finished questions, with the one kept while no page was collecting handed over as soon as a page starts collecting. */
    val transcripts: SharedFlow<SpokenText> = transcriptFlow.onSubscription {
        takePending(System.currentTimeMillis())?.let { emit(it) }
    }

    fun publish(value: VoiceStatus) {
        statusFlow.value = value
    }

    fun fail(message: String?) {
        errorFlow.value = message?.let { VoiceError(++errorCount, it) }
    }

    /** A finished question, with the onset marked for its turn and the language the recogniser heard it in: to the page
     * at once when one is collecting, kept for [TRANSCRIPT_KEEP_MS] when none is. */
    @Synchronized
    fun transcribed(spoken: Spoken) {
        val item = SpokenText(spoken.text, onset.take(), spoken.language)
        if (pageAttached && transcriptFlow.subscriptionCount.value > 0) {
            transcriptFlow.tryEmit(item)
            return
        }
        pendingTranscript = item
        pendingTranscriptAtMs = System.currentTimeMillis()
    }

    @Synchronized
    fun transcribed(text: String) {
        transcribed(Spoken(text))
    }

    /** The question kept while no page was collecting, once, while it is not older than [TRANSCRIPT_KEEP_MS]; null when none or too old. */
    @Synchronized
    fun takePending(nowMs: Long): SpokenText? {
        val spoken = pendingTranscript ?: return null
        pendingTranscript = null
        if (nowMs - pendingTranscriptAtMs > TRANSCRIPT_KEEP_MS) return null
        return spoken
    }
}
