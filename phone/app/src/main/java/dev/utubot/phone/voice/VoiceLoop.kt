package dev.utubot.phone.voice

import dev.utubot.phone.net.PhoneApi
import dev.utubot.phone.state.errorLine
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch

enum class VoiceState { Idle, Listening, Recording, Transcribing, Asking, Speaking }

data class VoiceStatus(val state: VoiceState = VoiceState.Idle, val elapsedS: Int = 0, val wakeActive: Boolean = false)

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
 * The voice loop: idle, listening, recording, transcribing, listening. The transcript goes to [onTranscript]
 * (the page runs the question and speaks the answer through the bridge).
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
) {
    private val status = MutableStateFlow(VoiceStatus(wakeActive = wake != null))
    val state: StateFlow<VoiceStatus> = status.asStateFlow()

    private var recorder: PromptRecorder? = null
    private var job: Job? = null

    @Synchronized
    fun start() {
        if (status.value.state == VoiceState.Idle) set(VoiceState.Listening)
    }

    @Synchronized
    fun stop() {
        job?.cancel()
        job = null
        recorder = null
        speaker.stop()
        set(VoiceState.Idle)
    }

    /** The mic button: starts a prompt, or ends the running one. */
    @Synchronized
    fun tap() {
        when (status.value.state) {
            VoiceState.Idle -> {
                set(VoiceState.Listening)
                beginPrompt()
            }
            VoiceState.Listening, VoiceState.Speaking -> beginPrompt()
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
                }
            }
            VoiceState.Listening, VoiceState.Speaking -> {
                if (wake?.detect(frame) == true) beginPrompt()
            }
            else -> Unit
        }
    }

    private fun beginPrompt() {
        job?.cancel()
        job = null
        speaker.stop()
        cue.heard()
        recorder = PromptRecorder(timeoutS())
        status.value = status.value.copy(state = VoiceState.Recording, elapsedS = 0)
    }

    private fun handle(result: PromptResult) {
        recorder = null
        cue.finished()
        if (result.reason == EndReason.USER_CANCEL) {
            set(VoiceState.Listening)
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
        if (s == VoiceState.Transcribing || s == VoiceState.Asking || s == VoiceState.Speaking) set(VoiceState.Listening)
    }

    private fun set(state: VoiceState) {
        status.value = status.value.copy(state = state, elapsedS = 0)
    }
}
