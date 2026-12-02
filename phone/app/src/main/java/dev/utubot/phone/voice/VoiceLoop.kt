package dev.utubot.phone.voice

import dev.utubot.phone.net.PhoneApi
import dev.utubot.phone.state.errorLine
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch

enum class VoiceState { Idle, Listening, Recording, Transcribing, Asking, Speaking }

data class VoiceStatus(val state: VoiceState = VoiceState.Idle, val elapsedS: Int = 0, val wakeActive: Boolean = false)

/** The live input level while recording is in this many steps, and refreshed at most every [LEVEL_INTERVAL_MS]. */
const val LEVEL_STEPS = 8
const val LEVEL_INTERVAL_MS = 100L

/** How long a tap on a speaking app waits for the page to confirm its audio stopped before it records anyway. */
const val STOP_WAIT_MS = 1_500L

/** The longest the app may be Speaking without a new word from the page (a page that died cannot say it ended). */
const val MAX_SPEAKING_MS = 180_000L

interface WakeDetector {
    fun detect(frame: ShortArray): Boolean
}

interface Speaker {
    suspend fun speak(text: String)
    fun stop()
}

interface Cue {
    fun heard()
    fun finished()
}

private const val MS_PER_SECOND = 1000

/**
 * The voice loop, one turn at a time: rest, recording, transcribing, rest. Rest is Listening while a wake word is
 * active (the only state that listens for anything) and Idle otherwise. The transcript goes to [onTranscript]
 * (the page runs the question and speaks the answer through the bridge).
 * While the app plays audio (the page tells through [playbackStarted] and [playbackEnded]) the state is Speaking and
 * frames are ignored: the loop never records, runs the voice detector or listens for the wake word over its own voice.
 * Audio frames come in through [onFrame]; everything else is injected so the loop runs in unit tests.
 */
class VoiceLoop(
    private val scope: CoroutineScope,
    private val api: PhoneApi,
    private val wake: WakeDetector?,
    private val speaker: Speaker,
    private val cue: Cue,
    private val timeoutS: () -> Int,
    private val language: String?,
    private val onTranscript: (String) -> Unit,
    private val onError: (String) -> Unit,
    private val onStopPlayback: () -> Unit = {},
    private val onPlaybackStuck: () -> Unit = {},
) {
    private val status = MutableStateFlow(VoiceStatus(wakeActive = wake != null))
    val state: StateFlow<VoiceStatus> = status.asStateFlow()

    private val levelFlow = MutableStateFlow(0)
    val level: StateFlow<Int> = levelFlow.asStateFlow()

    private var recorder: PromptRecorder? = null
    private var job: Job? = null
    private var appPlaying = false
    private var promptAfterStop = false
    private var lastLevelAtMs = -LEVEL_INTERVAL_MS
    private var watchdog: Job? = null
    private var stopWait: Job? = null

    /** Where a turn ends: Speaking while the app still plays audio, else Listening (wake word on) or Idle. */
    private fun rest() = set(
        when {
            appPlaying -> VoiceState.Speaking
            wake != null -> VoiceState.Listening
            else -> VoiceState.Idle
        },
    )

    @Synchronized
    fun start() {
        if (status.value.state == VoiceState.Idle) rest()
    }

    /** The app starts playing audio. A turn that is already recording or being transcribed goes on; it rests in Speaking afterwards. */
    @Synchronized
    fun playbackStarted() {
        if (!appPlaying) {
            appPlaying = true
            watchdog?.cancel()
            watchdog = scope.launch {
                delay(MAX_SPEAKING_MS)
                playbackStuck()
            }
        }
        val s = status.value.state
        if (s == VoiceState.Idle || s == VoiceState.Listening) set(VoiceState.Speaking)
    }

    @Synchronized
    fun playbackEnded() {
        appPlaying = false
        watchdog?.cancel()
        watchdog = null
        if (status.value.state != VoiceState.Speaking) {
            promptAfterStop = false
            return
        }
        if (promptAfterStop) beginPrompt() else rest()
    }

    @Synchronized
    private fun playbackStuck() {
        if (!appPlaying) return
        onPlaybackStuck()
        playbackEnded()
    }

    @Synchronized
    private fun stopWaitOver() {
        if (!promptAfterStop) return
        onPlaybackStuck()
        appPlaying = false
        beginPrompt()
    }

    @Synchronized
    fun stop() {
        job?.cancel()
        job = null
        recorder = null
        speaker.stop()
        watchdog?.cancel()
        stopWait?.cancel()
        appPlaying = false
        promptAfterStop = false
        set(VoiceState.Idle)
    }

    /** The mic button: starts a prompt, or ends the running one. */
    @Synchronized
    fun tap() {
        when (status.value.state) {
            VoiceState.Idle, VoiceState.Listening -> beginPrompt()
            VoiceState.Speaking -> {
                speaker.stop()
                promptAfterStop = true
                onStopPlayback()
                if (promptAfterStop) {
                    if (!appPlaying) {
                        beginPrompt()
                    } else {
                        stopWait = scope.launch {
                            delay(STOP_WAIT_MS)
                            stopWaitOver()
                        }
                    }
                }
            }
            VoiceState.Recording -> recorder?.let { handle(it.finish(EndReason.USER_DONE)) }
            VoiceState.Transcribing, VoiceState.Asking -> Unit
        }
    }

    @Synchronized
    fun cancelPrompt() {
        if (status.value.state == VoiceState.Recording) recorder?.let { handle(it.finish(EndReason.USER_CANCEL)) }
    }

    @Synchronized
    fun onFrame(frame: ShortArray, count: Int = frame.size) {
        when (status.value.state) {
            VoiceState.Recording -> recorder?.let { rec ->
                val result = rec.processFrame(frame, count)
                if (result != null) {
                    handle(result)
                } else {
                    val seconds = (rec.elapsedMs / MS_PER_SECOND).toInt()
                    if (seconds != status.value.elapsedS) status.value = status.value.copy(elapsedS = seconds)
                    if (rec.elapsedMs - lastLevelAtMs >= LEVEL_INTERVAL_MS) {
                        lastLevelAtMs = rec.elapsedMs
                        levelFlow.value = (rec.level * LEVEL_STEPS).toInt().coerceIn(0, LEVEL_STEPS)
                    }
                }
            }
            VoiceState.Listening -> {
                if (wake?.detect(frame) == true) beginPrompt()
            }
            else -> Unit
        }
    }

    private fun beginPrompt() {
        job?.cancel()
        job = null
        stopWait?.cancel()
        promptAfterStop = false
        speaker.stop()
        cue.heard()
        recorder = PromptRecorder(timeoutS())
        lastLevelAtMs = -LEVEL_INTERVAL_MS
        levelFlow.value = 0
        status.value = status.value.copy(state = VoiceState.Recording, elapsedS = 0)
    }

    private fun handle(result: PromptResult) {
        recorder = null
        cue.finished()
        if (result.reason == EndReason.USER_CANCEL) {
            rest()
            return
        }
        set(VoiceState.Transcribing)
        job = scope.launch {
            try {
                val text = api.speech(result.wav, language)
                onTranscript(text)
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                onError(errorLine(e))
            } finally {
                backToListening()
            }
        }
    }

    @Synchronized
    private fun backToListening() {
        val s = status.value.state
        if (s == VoiceState.Transcribing || s == VoiceState.Asking) rest()
    }

    private fun set(state: VoiceState) {
        levelFlow.value = 0
        status.value = status.value.copy(state = state, elapsedS = 0)
    }
}
