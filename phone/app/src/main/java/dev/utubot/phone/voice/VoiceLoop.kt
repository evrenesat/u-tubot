package dev.utubot.phone.voice

import dev.utubot.phone.audio.SAMPLE_RATE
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

/** The live input level is in this many steps. While recording it is refreshed at most every [LEVEL_INTERVAL_MS]; while the wake word listens, every [LISTEN_LEVEL_INTERVAL_MS]. */
const val LEVEL_STEPS = 8
const val LEVEL_INTERVAL_MS = 100L
const val LISTEN_LEVEL_INTERVAL_MS = 250L

/** The live input level and whether the user's speech has started: one state, so the page's meter and "I hear you" never lag apart. */
data class MicLevel(val level: Int = 0, val speech: Boolean = false)

/** How long a tap on a speaking app waits for the page to confirm its audio stopped before it records anyway. */
const val STOP_WAIT_MS = 1_500L

/** A tap that arrives this soon after a prompt started is a double dispatch, not a request to send: it is ignored. */
const val TAP_DEBOUNCE_MS = 400L

/** The longest the app may be Speaking without a new word from the page (a page that died cannot say it ended). */
const val MAX_SPEAKING_MS = 180_000L

interface WakeDetector {
    /** The id of the keyword that fired on this frame ([KEYWORD_ASK] starts a prompt), or null. */
    fun detect(frame: ShortArray): String?

    /**
     * Called on every entry to Listening: forget what was decided so far (the detector keeps its audio buffers, because the
     * loop keeps feeding it through [feed]) and ignore the next few chunks.
     */
    fun reset() = Unit

    /** Audio heard while no keyword may fire (recording, transcribing, the hold-off): keeps the detector's buffers current. */
    fun feed(frame: ShortArray) = Unit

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
private const val NANOS_PER_MS = 1_000_000L

/** Shown when a wake-started prompt turned out to be the app's own voice. */
const val ECHO_HINT = "Sounded like my own voice, ignored"

/** What started a prompt by voice: the wake word while listening, or while the app was speaking. */
private enum class Trigger { Wake, BargeIn }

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
    private val log: (String) -> Unit = {},
    private val clockMs: () -> Long = { System.nanoTime() / NANOS_PER_MS },
    private val onPromptStart: () -> Unit = {},
) {
    private val status = MutableStateFlow(VoiceStatus(wakeActive = wake != null, wakePhrase = if (wake != null) wakePhrase else ""))

    /** Listening time, triggers and false triggers; [WakeStats.drain] hands them to the device report. */
    val stats = WakeStats()
    private val preTrigger = PreTriggerBuffer()
    private var wakePrompt: Trigger? = null
    private var pendingWake: Trigger? = null
    private var ducked = false
    private var holdOff: Job? = null
    val state: StateFlow<VoiceStatus> = status.asStateFlow()

    private val micFlow = MutableStateFlow(MicLevel())
    val mic: StateFlow<MicLevel> = micFlow.asStateFlow()

    private var listenLevelAtMs = -LISTEN_LEVEL_INTERVAL_MS
    private var listenFrames = 0L

    private var recorder: PromptRecorder? = null
    private var job: Job? = null
    private var appPlaying = false
    private var promptAfterStop = false
    private var lastLevelAtMs = -LEVEL_INTERVAL_MS
    private var lastMeterS = -1
    private var recordingStartedMs = 0L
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
        set(next, "rest")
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
        if (s == VoiceState.Idle || s == VoiceState.Listening) set(VoiceState.Speaking, "playback started")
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
            promptAfterStop -> beginPrompt("playback ended")
            wake == null -> rest()
            else -> {
                holdOff?.cancel()
                holdOff = scope.launch {
                    delay(holdOffMs)
                    holdOffOver()
                }
            }
        }
    }

    @Synchronized
    private fun holdOffOver() {
        if (!appPlaying && status.value.state == VoiceState.Speaking) rest()
    }

    /**
     * The page never ended its audio. [onPlaybackStuck] resets the playback gate, which calls back into this loop, so it runs
     * outside the loop's lock: the gate's callbacks take the gate's lock and then the loop's, never the other way round.
     */
    private fun playbackStuck() {
        if (!synchronized(this) { appPlaying }) return
        onPlaybackStuck()
        playbackEnded()
    }

    private fun stopWaitOver() {
        if (!synchronized(this) { promptAfterStop }) return
        onPlaybackStuck()
        synchronized(this) {
            if (!promptAfterStop) return
            appPlaying = false
            beginPrompt("page did not confirm the stop")
        }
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
        wakePrompt = null
        pendingWake = null
        appPlaying = false
        promptAfterStop = false
        set(VoiceState.Idle, "stop")
    }

    /** The mic button: starts a prompt, or ends the running one. [source] names who tapped, for the log. */
    @Synchronized
    fun tap(source: String = "unknown") {
        val s = status.value.state
        log("tap from $source in $s")
        when (s) {
            VoiceState.Idle, VoiceState.Listening -> beginPrompt("tap from $source")
            VoiceState.Speaking -> stopAndPrompt()
            VoiceState.Recording -> {
                val rec = recorder ?: return
                val sinceStart = clockMs() - recordingStartedMs
                if (sinceStart < TAP_DEBOUNCE_MS) {
                    log("tap from $source ignored: recording started $sinceStart ms ago (debounce $TAP_DEBOUNCE_MS ms)")
                    return
                }
                handle(rec.finish(EndReason.USER_DONE))
            }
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
                beginPrompt("stop then prompt")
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
                    if (seconds != lastMeterS) {
                        lastMeterS = seconds
                        val meter = rec.takeMeter()
                        log("recording ${seconds}s peak ${meter.peak} rms ${meter.rms} threshold ${rec.threshold} speech ${rec.speechStarted}")
                    }
                    if (seconds != status.value.elapsedS) status.value = status.value.copy(elapsedS = seconds)
                    if (rec.elapsedMs - lastLevelAtMs >= LEVEL_INTERVAL_MS) {
                        lastLevelAtMs = rec.elapsedMs
                        micFlow.value = MicLevel((rec.level * LEVEL_STEPS).toInt().coerceIn(0, LEVEL_STEPS), rec.speechStarted)
                    }
                    wake?.feed(frame)
                }
            }
            VoiceState.Listening -> {
                stats.listened(count)
                listenLevel(frame, count)
                if (onTriggerAudio != null) preTrigger.push(frame, count)
                if (wake != null && vad.isSpeech(frame, count) && wake.detect(frame) == KEYWORD_ASK) {
                    stats.trigger()
                    onTriggerAudio?.invoke(preTrigger.snapshot())
                    pendingWake = Trigger.Wake
                    beginPrompt("wake word")
                }
            }
            VoiceState.Speaking -> {
                if (onTriggerAudio != null) preTrigger.push(frame, count)
                if (wake == null) return
                if (!appPlaying) {
                    wake.feed(frame)
                } else if (vad.isSpeech(frame, count) && wake.detect(frame) == KEYWORD_ASK) {
                    stats.bargeInTrigger()
                    onTriggerAudio?.invoke(preTrigger.snapshot())
                    pendingWake = Trigger.BargeIn
                    log("barge-in: wake word while the app speaks")
                    stopAndPrompt()
                }
            }
            else -> wake?.feed(frame)
        }
    }

    /** The wake word's own live level, a few times a second: the ambient indicator on the page. */
    private fun listenLevel(frame: ShortArray, count: Int) {
        listenFrames += count
        val ms = listenFrames * MS_PER_SECOND / SAMPLE_RATE
        if (ms - listenLevelAtMs < LISTEN_LEVEL_INTERVAL_MS) return
        listenLevelAtMs = ms
        micFlow.value = MicLevel((frameLevel(frame, count) * LEVEL_STEPS).toInt().coerceIn(0, LEVEL_STEPS))
    }

    private fun beginPrompt(reason: String) {
        job?.cancel()
        job = null
        stopWait?.cancel()
        holdOff?.cancel()
        promptAfterStop = false
        wakePrompt = pendingWake
        pendingWake = null
        speaker.stop()
        onPromptStart()
        cue.heard()
        recorder = PromptRecorder(timeoutS())
        recordingStartedMs = clockMs()
        lastLevelAtMs = -LEVEL_INTERVAL_MS
        lastMeterS = -1
        set(VoiceState.Recording, reason)
    }

    private fun handle(result: PromptResult) {
        recorder = null
        if (result.reason != EndReason.NO_SPEECH) cue.finished()
        val fromWake = wakePrompt
        wakePrompt = null
        log("recording ended: ${result.reason}, ${result.durationMs} ms, ${result.wav.size} bytes")
        if (result.reason == EndReason.USER_CANCEL) {
            fromWake?.let(::falseTrigger)
            rest()
            return
        }
        if (result.reason == EndReason.NO_SPEECH) {
            fromWake?.let(::falseTrigger)
            onError(NO_SPEECH_HINT)
            rest()
            return
        }
        set(VoiceState.Transcribing, "recording ${result.reason}")
        job = scope.launch {
            try {
                val text = api.speech(result.wav, language)
                if (fromWake != null && echo.isEcho(text)) {
                    falseTrigger(fromWake)
                    onError(ECHO_HINT)
                } else {
                    if (fromWake != null && text.isBlank()) falseTrigger(fromWake)
                    onTranscript(text)
                }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                if (fromWake != null && isNoSpeech(e)) falseTrigger(fromWake)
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

    private fun falseTrigger(kind: Trigger) = when (kind) {
        Trigger.Wake -> stats.falseTrigger()
        Trigger.BargeIn -> stats.bargeInFalseTrigger()
    }

    /** Every state change goes through here, so the barge-in threshold and the ducked volume follow the state and nothing else. */
    private fun set(state: VoiceState, reason: String) {
        val speakingWithWake = wake != null && state == VoiceState.Speaking
        wake?.setBargeIn(speakingWithWake)
        duck(speakingWithWake)
        micFlow.value = MicLevel()
        if (state != status.value.state) log("state ${status.value.state} -> $state ($reason)")
        status.value = status.value.copy(state = state, elapsedS = 0)
    }

    private fun duck(on: Boolean) {
        if (ducked == on) return
        ducked = on
        speaker.setVolume(if (on) BARGE_IN_DUCK_VOLUME else 1f)
        onDuck(on)
    }
}
