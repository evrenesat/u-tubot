package dev.utubot.phone.voice

import dev.utubot.phone.model.Ask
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
    private val askFlow = MutableSharedFlow<Ask>(extraBufferCapacity = ASK_BUFFER)

    val status: StateFlow<VoiceStatus> = statusFlow.asStateFlow()
    val error: StateFlow<String?> = errorFlow.asStateFlow()
    val asks: SharedFlow<Ask> = askFlow.asSharedFlow()

    fun publish(value: VoiceStatus) {
        statusFlow.value = value
    }

    fun fail(message: String?) {
        errorFlow.value = message
    }

    fun asked(ask: Ask) {
        askFlow.tryEmit(ask)
    }
}
