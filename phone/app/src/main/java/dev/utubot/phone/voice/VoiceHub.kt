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
    private val errorFlow = MutableStateFlow<String?>(null)
    private val transcriptFlow = MutableSharedFlow<String>(extraBufferCapacity = ASK_BUFFER)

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
