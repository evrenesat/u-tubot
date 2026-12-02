package dev.utubot.phone.voice

import dev.utubot.phone.net.ApiException
import dev.utubot.phone.net.NO_SPEECH_MESSAGE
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

data class VoiceStatus(
    val state: VoiceState = VoiceState.Idle,
    val elapsedS: Int = 0,
    val wakeActive: Boolean = false,
    val wakePhrase: String = "",
)

/** The live input level while recording is in this many steps, and refreshed at most every [LEVEL_INTERVAL_MS]. */
const val LEVEL_STEPS = 8
const val LEVEL_INTERVAL_MS = 100L

/** How long a tap on a speaking app waits for the page to confirm its audio stopped before it records anyway. */
const val STOP_WAIT_MS = 1_500L

/** The longest the app may be Speaking without a new word from the page (a page that died cannot say it ended). */
const val MAX_SPEAKING_MS = 180_000L

interface WakeDetector {
    /** The id of the keyword that fired on this frame ([KEYWORD_ASK] starts a prompt), or null. */
    fun detect(frame: ShortArray): String?

    /** Called on every entry to Listening: forget the audio heard so far, so nothing before it counts. */
    fun reset() = Unit

    /** On while the app speaks: only a clearly spoken wake word counts then. */
    fun setBargeIn(on: Boolean) = Unit

    /** Chunks that took longer than the audio they cover (the detector fell behind). */
    val overruns: Int get() = 0
}

interface Speaker {
    suspend fun speak(text: String)
    fun stop()

    /** The volume of what is spoken next, 0 to 1. */
    fun setVolume(volume: Float) = Unit
}

interface Cue {
    fun heard()
    fun finished()
}

private const val MS_PER_SECOND = 1000

private fun isNoSpeech(e: Exception) = e is ApiException && e.message == NO_SPEECH_MESSAGE

/**
 * The voice loop, one turn at a time: rest, recording, transcribing, rest. Rest is Listening while a wake word is
 * active (the only state that listens for anything) and Idle otherwise. The transcript goes to [onTranscript]
 * (the page runs the question and speaks the answer through the bridge).
 * While the app plays audio (the page tells through [playbackStarted] and [playbackEnded]) the state is Speaking: the loop
 * never records or runs the voice detector then. With a wake word, frames go to that detector only, at the raised barge-in
 * threshold and with the app's volume ducked; a hit stops all playback and starts a prompt. After the playback ends the
 * loop waits [holdOffMs] before it listens again, so the tail of the app's voice is not scored. A transcript that repeats
 * what the app spoke lately ([spoke]) is dropped.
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
    private val wakePhrase: String = "",
    private val holdOffMs: Long = PLAYBACK_HOLD_OFF_MS,
    private val onTriggerAudio: ((ShortArray) -> Unit)? = null,
    private val onDuck: (Boolean) -> Unit = {},
    private val vad: Vad = Vad.AlwaysOn,
    private val echo: SpokenEcho = SpokenEcho(),
) {
    private val status = MutableStateFlow(VoiceStatus(wakeActive = wake != null, wakePhrase = if (wake != null) wakePhrase else ""))

    /** Listening time, triggers and false triggers; [WakeStats.drain] hands them to the device report. */
    val stats = WakeStats()
    private val preTrigger = PreTriggerBuffer()
    private var wakePrompt = false
    private var pendingWake = false
    private var ducked = false
    private var holdOff: Job? = null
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
    private fun rest() {
        val next = when {
            appPlaying -> VoiceState.Speaking
            wake != null -> VoiceState.Listening
            else -> VoiceState.Idle
        }
        if (next == VoiceState.Listening) {
            wake?.reset()
            preTrigger.clear()
        }
        set(next)
    }

    @Synchronized
    fun start() {
        if (status.value.state == VoiceState.Idle) rest()
    }

    /** The app starts playing audio. A turn that is already recording or being transcribed goes on; it rests in Speaking afterwards. */
    @Synchronized
    fun playbackStarted() {
        holdOff?.cancel()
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
        when {
            promptAfterStop -> beginPrompt()
            wake == null -> rest()
            else -> holdOff = scope.launch {
                delay(holdOffMs)
                holdOffOver()
            }
        }
    }

    @Synchronized
    private fun holdOffOver() {
        if (!appPlaying && status.value.state == VoiceState.Speaking) rest()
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
        holdOff?.cancel()
        wakePrompt = false
        pendingWake = false
        appPlaying = false
        promptAfterStop = false
        set(VoiceState.Idle)
    }

    /** The mic button: starts a prompt, or ends the running one. */
    @Synchronized
    fun tap() {
        when (status.value.state) {
            VoiceState.Idle, VoiceState.Listening -> beginPrompt()
            VoiceState.Speaking -> stopAndPrompt()
            VoiceState.Recording -> recorder?.let { handle(it.finish(EndReason.USER_DONE)) }
            VoiceState.Transcribing, VoiceState.Asking -> Unit
        }
    }

    /** Stops everything the app plays, then records a prompt once the page confirms (or [STOP_WAIT_MS] passed). */
    private fun stopAndPrompt() {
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

    /** What the app just said aloud (the page or the phone's voice): a transcript that repeats it is not a question. */
    fun spoke(text: String) = echo.spoke(text)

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
                stats.listened(count)
                if (onTriggerAudio != null) preTrigger.push(frame, count)
                if (wake != null && vad.isSpeech(frame, count) && wake.detect(frame) == KEYWORD_ASK) {
                    stats.trigger()
                    onTriggerAudio?.invoke(preTrigger.snapshot())
                    pendingWake = true
                    beginPrompt()
                }
            }
            VoiceState.Speaking -> {
                if (onTriggerAudio != null) preTrigger.push(frame, count)
                if (wake != null && appPlaying && vad.isSpeech(frame, count) && wake.detect(frame) == KEYWORD_ASK) {
                    stats.trigger()
                    onTriggerAudio?.invoke(preTrigger.snapshot())
                    pendingWake = true
                    stopAndPrompt()
                }
            }
            else -> Unit
        }
    }

    private fun beginPrompt() {
        job?.cancel()
        job = null
        stopWait?.cancel()
        holdOff?.cancel()
        promptAfterStop = false
        wakePrompt = pendingWake
        pendingWake = false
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
        val fromWake = wakePrompt
        wakePrompt = false
        if (result.reason == EndReason.USER_CANCEL) {
            if (fromWake) stats.falseTrigger()
            rest()
            return
        }
        set(VoiceState.Transcribing)
        job = scope.launch {
            try {
                val text = api.speech(result.wav, language)
                if (echo.isEcho(text)) {
                    if (fromWake) stats.falseTrigger()
                } else {
                    if (fromWake && text.isBlank()) stats.falseTrigger()
                    onTranscript(text)
                }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                if (fromWake && isNoSpeech(e)) stats.falseTrigger()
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
        val was = status.value.state
        if (wake != null && state == VoiceState.Speaking && was != VoiceState.Speaking) {
            wake.reset()
            wake.setBargeIn(true)
        }
        if (wake != null && state != VoiceState.Speaking && was == VoiceState.Speaking) wake.setBargeIn(false)
        duck(wake != null && state == VoiceState.Speaking)
        levelFlow.value = 0
        status.value = status.value.copy(state = state, elapsedS = 0)
    }

    private fun duck(on: Boolean) {
        if (ducked == on) return
        ducked = on
        speaker.setVolume(if (on) BARGE_IN_DUCK_VOLUME else 1f)
        onDuck(on)
    }
}
