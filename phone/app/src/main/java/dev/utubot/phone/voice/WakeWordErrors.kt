package dev.utubot.phone.voice

import ai.picovoice.porcupine.PorcupineActivationException
import ai.picovoice.porcupine.PorcupineActivationLimitException
import ai.picovoice.porcupine.PorcupineActivationRefusedException
import ai.picovoice.porcupine.PorcupineActivationThrottledException
import ai.picovoice.porcupine.PorcupineInvalidArgumentException

const val LOG_TAG = "UtubotVoice"

fun wakeWordErrorText(error: Throwable): String = when (error) {
    is PorcupineActivationRefusedException, is PorcupineActivationLimitException ->
        "Picovoice refused this key (device limit reached or key reset). Check your Picovoice Console, then enter the key again in Settings."
    is PorcupineActivationThrottledException -> "Picovoice is throttling this key; try again later."
    is PorcupineActivationException -> "Picovoice could not activate this key (offline?)."
    is PorcupineInvalidArgumentException -> "The wake word key looks invalid."
    else -> "${error.javaClass.simpleName}: ${error.message.orEmpty()}"
}
