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
    private val followUpFlow = MutableSharedFlow<Pair<String, String>>(extraBufferCapacity = ASK_BUFFER)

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

    /** The answer the page shows (its research id), or null on any other page; the follow-up window needs it. */
    @Volatile var openAnswer: String? = null

    /** Asks the page to stop everything it plays; set by the screen that holds the WebView. */
    @Volatile var stopPage: (() -> Unit)? = null

    /** Asks the page to duck (true) or restore (false) its audio volume; set by the screen that holds the WebView. */
    @Volatile var duckPage: ((Boolean) -> Unit)? = null

    fun setLevel(value: Int) {
        levelFlow.value = value
    }

    val status: StateFlow<VoiceStatus> = statusFlow.asStateFlow()
    val error: StateFlow<String?> = errorFlow.asStateFlow()
    val transcripts: SharedFlow<String> = transcriptFlow.asSharedFlow()

    /** A spoken follow-up (text, the research it follows), from the follow-up window after an answer. */
    val followUps: SharedFlow<Pair<String, String>> = followUpFlow.asSharedFlow()

    fun publish(value: VoiceStatus) {
        statusFlow.value = value
    }

    fun fail(message: String?) {
        errorFlow.value = message
    }

    fun transcribed(text: String) {
        transcriptFlow.tryEmit(text)
    }

    fun followUp(text: String, parentId: String) {
        followUpFlow.tryEmit(text to parentId)
    }
}
