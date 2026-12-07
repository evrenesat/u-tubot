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

/** What a tap is told when the microphone is given up and the recording therefore does not start. */
const val DEFAULT_PAUSED_TEXT = "Microphone released. Recording did not start."

data class VoiceStatus(
    val state: VoiceState = VoiceState.Idle,
    val elapsedS: Int = 0,
    /** The recording's limit in seconds while a prompt timeout is on (the shorter of it and the cap); 0 when it is off. */
    val timeoutS: Int = 0,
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

/** A wake-started recording ignores the wake word for this long (the start phrase itself). */
const val WAKE_STOP_HOLD_MS = 3_000L

/** A wake word that ends a recording cuts this much audio from its end, so the phrase is not sent. */
const val WAKE_PHRASE_TRIM_MS = 1_500L

/** An untapped capture (wake or barge-in) ends this long after its speech stopped, once speech started. */
const val WAKE_SILENCE_END_MS = 2_500L

/** Shown when a recording had too little voice in it to be sent; never spoken. */
fun nothingHeard(rms: Int, threshold: Int): String = "I didn't hear words. Level $rms (needs $threshold). Speak closer or raise Input gain."

/**
 * A wake or barge-in capture with less voiced time than this is no speech: it is discarded without an upload or a message.
 * About the shortest real word (e.g. "stop") above the noise floor; anything longer is sent and the server drops noise it cannot read.
 */
const val WAKE_SPEECH_MIN_MS = 350L

const val WAKE_SENT = "sent"
const val WAKE_NO_SPEECH = "no_speech"
const val WAKE_CANCELLED = "cancelled"

/** Shown when a recording is too long for the speech route (HTTP 413); the question is not kept. */
const val TOO_LONG_TEXT = "That recording was too long; please ask a shorter question"

/** Shown when the server understood no words in a recording that had voice; never spoken, never sent as a question. */
const val NO_WORDS = "I didn't catch any words"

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

    /** The score of the wake keyword on the latest chunk, for the trigger's telemetry. */
    fun score(): Float = 0f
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

/** Shown when a wake-started prompt turned out to be the app's own voice. */
const val ECHO_HINT = "Sounded like my own voice, ignored"

/** What started a prompt by voice: the wake word while listening, or while the app was speaking. */
private enum class Trigger { Wake, BargeIn }

private const val HTTP_TOO_LARGE = 413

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
    private val maxRecordS: () -> Int,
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
    private val promptTimeoutS: () -> Int = { DEFAULT_PROMPT_TIMEOUT_S },
    private val log: (String) -> Unit = {},
    private val isPaused: () -> Boolean = { false },
    private val pausedText: () -> String = { DEFAULT_PAUSED_TEXT },
    private val onRefused: () -> Unit = {},
    private val wakeSpeechMs: Long = WAKE_SPEECH_MIN_MS,
    private val wakeMaxRecordS: () -> Int = { DEFAULT_WAKE_MAX_RECORD_S },
) {
    private val status = MutableStateFlow(VoiceStatus(wakeActive = wake != null, wakePhrase = if (wake != null) wakePhrase else ""))

    init {
        alive.incrementAndGet()
    }

    /** Listening time, triggers and false triggers; [WakeStats.drain] hands them to the device report. */
    val stats = WakeStats()
    private val preTrigger = PreTriggerBuffer()
    private var wakePrompt: Trigger? = null
    private var pendingWake: Trigger? = null
    private var wakeAtMs = 0L
    private var wakeScore = 0f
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
    private var paused = false

    /** Where a turn ends: Speaking while the app still plays audio, else Listening (wake word on) or Idle. */
    private fun rest() {
        val next = when {
            appPlaying -> VoiceState.Speaking
            wake != null && !paused -> VoiceState.Listening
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

    /** The microphone is given to another client: any turn in progress is dropped and the loop rests in Idle until [resume]. */
    @Synchronized
    fun pause() {
        paused = true
        job?.cancel()
        job = null
        recorder = null
        stopWait?.cancel()
        holdOff?.cancel()
        wakePrompt = null
        pendingWake = null
        promptAfterStop = false
        set(VoiceState.Idle)
    }

    /** The microphone is ours again: rest as a fresh turn would (Listening with a wake word, else Idle or Speaking). */
    @Synchronized
    fun resume() {
        paused = false
        if (status.value.state == VoiceState.Idle) rest()
    }

    /** The app starts playing audio. A turn that is already recording or being transcribed goes on; it rests in Speaking afterwards. */
    @Synchronized
    fun playbackStarted() {
        holdOff?.cancel()
        if (!appPlaying) {
            appPlaying = true
            wake?.setBargeIn(true)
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
        wake?.setBargeIn(false)
        watchdog?.cancel()
        watchdog = null
        if (status.value.state != VoiceState.Speaking) {
            promptAfterStop = false
            return
        }
        when {
            promptAfterStop -> beginPrompt()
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
            wake?.setBargeIn(false)
            beginPrompt()
        }
    }

    @Synchronized
    fun stop() {
        if (stopped) return
        stopped = true
        alive.decrementAndGet()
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
        wake?.setBargeIn(false)
        promptAfterStop = false
        set(VoiceState.Idle)
    }

    /** The mic button: starts a prompt, stops the app and asks, or ends the running recording. */
    @Synchronized
    fun tap() {
        when (status.value.state) {
            VoiceState.Idle, VoiceState.Listening -> {
                if (appPlaying) {
                    speaker.stop()
                    onStopPlayback()
                }
                beginPrompt()
            }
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
            if (!appPlaying || paused || isPaused()) {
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
        when (status.value.state) {
            VoiceState.Recording -> recorder?.let { handle(it.finish(EndReason.USER_CANCEL)) }
            else -> Unit
        }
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
                    val detector = wake
                    if (wakePrompt != null && detector != null) {
                        val heard = detector.detect(frame) == KEYWORD_ASK
                        if (heard && rec.elapsedMs >= WAKE_STOP_HOLD_MS) {
                            rec.trimTail(WAKE_PHRASE_TRIM_MS)
                            handle(rec.finish(EndReason.WAKE_STOP))
                        }
                    } else {
                        detector?.feed(frame)
                    }
                }
            }
            VoiceState.Listening -> {
                stats.listened(count)
                preTrigger.push(frame, count)
                if (wake != null && vad.isSpeech(frame, count) && wake.detect(frame) == KEYWORD_ASK) {
                    stats.trigger()
                    onTriggerAudio?.invoke(preTrigger.snapshot())
                    pendingWake = Trigger.Wake
                    beginPrompt()
                }
            }
            VoiceState.Speaking -> {
                preTrigger.push(frame, count)
                if (wake == null) return
                if (!appPlaying) {
                    wake.feed(frame)
                } else if (vad.isSpeech(frame, count) && wake.detect(frame) == KEYWORD_ASK) {
                    stats.bargeInTrigger()
                    onTriggerAudio?.invoke(preTrigger.snapshot())
                    pendingWake = Trigger.BargeIn
                    stopAndPrompt()
                }
            }
            else -> wake?.feed(frame)
        }
    }

    private fun beginPrompt() {
        if (paused || isPaused()) {
            val fromTap = pendingWake == null
            pendingWake = null
            promptAfterStop = false
            onError(pausedText())
            if (status.value.state == VoiceState.Speaking && !appPlaying) set(VoiceState.Idle)
            if (fromTap) onRefused()
            return
        }
        job?.cancel()
        job = null
        stopWait?.cancel()
        holdOff?.cancel()
        promptAfterStop = false
        wakePrompt = pendingWake
        val trigger = pendingWake
        pendingWake = null
        if (trigger == Trigger.Wake) {
            wakeAtMs = System.currentTimeMillis()
            wakeScore = wake?.score() ?: 0f
        }
        speaker.stop()
        cue.heard()
        val rec = if (trigger == null) {
            PromptRecorder(maxRecordS(), promptTimeoutS())
        } else {
            PromptRecorder(wakeMaxRecordS(), promptTimeoutS(), WAKE_SILENCE_END_MS)
        }
        log("capture start trigger=${triggerName(trigger)} app=${if (appPlaying) "playing" else "quiet"} state=${status.value.state}")
        if (wakePrompt != null) rec.preroll(preTrigger.snapshot(dropTailMs = WAKE_PHRASE_TRIM_MS))
        preTrigger.clear()
        recorder = rec
        lastLevelAtMs = -LEVEL_INTERVAL_MS
        set(VoiceState.Recording)
        status.value = status.value.copy(timeoutS = if (promptTimeoutS() > 0) rec.limitS else 0)
    }

    /**
     * A recording ends by the user (tap, wake phrase again), by cancel, or at its limit (the cap or the prompt timeout). A
     * cancel drops it; every other end is sent, the wake and barge-in ones through [send] as well.
     */
    private fun handle(result: PromptResult) {
        recorder = null
        cue.finished()
        val fromWake = wakePrompt
        wakePrompt = null
        if (result.reason == EndReason.USER_CANCEL) {
            logEnd(result, "dropped:cancelled")
            wakeEvent(fromWake, result, WAKE_CANCELLED)
            fromWake?.let(::falseTrigger)
            rest()
            return
        }
        send(result, fromWake)
    }

    /** A wake capture's end, for the device report: its time, score, voiced and recorded length, and outcome. */
    private fun wakeEvent(fromWake: Trigger?, result: PromptResult, outcome: String) {
        if (fromWake != Trigger.Wake) return
        stats.event(WakeEvent(wakeAtMs, wakeScore, result.voicedMs, (result.durationMs / MS_PER_SECOND).toInt(), outcome))
    }

    private fun logEnd(result: PromptResult, outcome: String) {
        val reason = when (result.reason) {
            EndReason.USER_DONE, EndReason.WAKE_STOP -> "user"
            EndReason.USER_CANCEL -> "cancel"
            EndReason.CAP -> "cap"
            EndReason.TIMEOUT -> "timeout"
            EndReason.SILENCE -> "silence"
        }
        log(
            "capture end reason=$reason ms=${result.durationMs} voicedMs=${result.voicedMs} rms=${result.rms} " +
                "floor=${result.floor} threshold=${result.threshold} peak=${result.peak} -> $outcome",
        )
    }

    /**
     * A wake or barge-in capture without speech (voiced time under [wakeSpeechMs]) is discarded silently: no upload, no message.
     * A tap capture with too little voice is not sent to the speech route either.
     */
    private fun send(result: PromptResult, fromWake: Trigger?) {
        if (fromWake != null && result.voicedMs < wakeSpeechMs) {
            logEnd(result, "dropped:no-speech")
            log("capture discarded: no speech, trigger=${triggerName(fromWake)}, voicedMs=${result.voicedMs}")
            wakeEvent(fromWake, result, WAKE_NO_SPEECH)
            falseTrigger(fromWake)
            rest()
            return
        }
        if (result.voicedMs < MIN_VOICED_MS) {
            logEnd(result, "dropped:no-voice")
            wakeEvent(fromWake, result, WAKE_NO_SPEECH)
            fromWake?.let(::falseTrigger)
            onError(nothingHeard(result.rms, result.threshold))
            rest()
            return
        }
        logEnd(result, "sending")
        wakeEvent(fromWake, result, WAKE_SENT)
        set(VoiceState.Transcribing)
        job = scope.launch {
            val started = System.currentTimeMillis()
            try {
                val text = api.speech(result.wav, language)
                log("speech: ${text.length} chars in ${System.currentTimeMillis() - started} ms")
                if (fromWake != null && echo.isEcho(text)) {
                    falseTrigger(fromWake)
                    onError(ECHO_HINT)
                } else if (text.isBlank()) {
                    if (fromWake != null) falseTrigger(fromWake)
                    onError(NO_WORDS)
                } else {
                    onTranscript(text)
                }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                if (fromWake != null && isNoSpeech(e)) falseTrigger(fromWake)
                log("speech error: ${errorLine(e)}")
                onError(if (e is ApiException && e.status == HTTP_TOO_LARGE) TOO_LONG_TEXT else errorLine(e))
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

    private fun triggerName(kind: Trigger?): String = when (kind) {
        Trigger.Wake -> "wake"
        Trigger.BargeIn -> "barge-in"
        null -> "tap"
    }

    private fun falseTrigger(kind: Trigger) = when (kind) {
        Trigger.Wake -> stats.falseTrigger()
        Trigger.BargeIn -> stats.bargeInFalseTrigger()
    }

    /** Every state change goes through here, so the barge-in threshold and the ducked volume follow the state and nothing else. */
    private fun set(state: VoiceState) {
        val speakingWithWake = wake != null && state == VoiceState.Speaking
        wake?.setBargeIn(appPlaying)
        duck(speakingWithWake)
        levelFlow.value = 0
        status.value = status.value.copy(state = state, elapsedS = 0, timeoutS = 0)
    }

    private var stopped = false

    companion object {
        private val alive = java.util.concurrent.atomic.AtomicInteger()

        /** Voice loops created and not yet stopped in this process; the self-check reports it next to the captures. */
        fun aliveCount(): Int = alive.get()
    }

    private fun duck(on: Boolean) {
        if (ducked == on) return
        ducked = on
        speaker.setVolume(if (on) BARGE_IN_DUCK_VOLUME else 1f)
        onDuck(on)
    }
}
