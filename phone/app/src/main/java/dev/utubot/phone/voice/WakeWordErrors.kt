package dev.utubot.phone.voice

const val LOG_TAG = "UtubotVoice"

fun wakeWordErrorText(error: Throwable): String {
    val detail = error.message?.takeIf { it.isNotBlank() }?.let { "${error.javaClass.simpleName}: $it" } ?: error.javaClass.simpleName
    return "The wake word model could not load ($detail). Push to talk still works."
}
