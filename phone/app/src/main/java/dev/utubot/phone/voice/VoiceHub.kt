package dev.utubot.phone.voice

import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asSharedFlow
import kotlinx.coroutines.flow.asStateFlow

private const val ASK_BUFFER = 8

/** Process-wide channel between the voice service and the screen. */
object VoiceHub {
    private val statusFlow = MutableStateFlow(VoiceStatus())
    private val levelFlow = MutableStateFlow(0)
    private val errorFlow = MutableStateFlow<String?>(null)
    private val transcriptFlow = MutableSharedFlow<String>(extraBufferCapacity = ASK_BUFFER)
    private val pauseReasons = linkedSetOf<String>()
    private val pausedFlow = MutableStateFlow(false)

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

    /** The setting "release the microphone when another app records" (off by default); the page's pause requests are ignored while off. */
    @Volatile var releaseEnabled = false
        private set

    /** Turns the setting on or off; off drops every pause at once, so the microphone is never left released. */
    @Synchronized
    fun setReleaseEnabled(on: Boolean) {
        releaseEnabled = on
        if (on || pauseReasons.isEmpty()) return
        pauseReasons.clear()
        pausedFlow.value = false
    }

    /** True while the microphone is given up: the page holds focus in a text field, or another app records (see [MicPauseControl]). */
    val paused: StateFlow<Boolean> = pausedFlow.asStateFlow()

    /** Gives the microphone up for [reason]; the loop rests in Idle until every reason is [resume]d. */
    @Synchronized
    fun pause(reason: String) {
        if (!releaseEnabled) return
        if (!pauseReasons.add(reason)) return
        pausedFlow.value = true
    }

    @Synchronized
    fun resume(reason: String) {
        if (!pauseReasons.remove(reason)) return
        if (pauseReasons.isNotEmpty()) return
        pausedFlow.value = false
    }

    fun setLevel(value: Int) {
        levelFlow.value = value
    }

    val status: StateFlow<VoiceStatus> = statusFlow.asStateFlow()
    val error: StateFlow<String?> = errorFlow.asStateFlow()
    val transcripts: SharedFlow<String> = transcriptFlow.asSharedFlow()

    fun publish(value: VoiceStatus) {
        statusFlow.value = value
    }

    fun fail(message: String?) {
        errorFlow.value = message
    }

    fun transcribed(text: String) {
        transcriptFlow.tryEmit(text)
    }
}
