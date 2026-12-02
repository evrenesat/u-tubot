package dev.utubot.phone.voice

/**
 * Tells whether a captured frame holds speech. The wake word gate uses it to skip the detector in silence, and a later long
 * recorder can use the same interface. The default says yes to everything; a speech model (a later step) replaces it.
 */
fun interface Vad {
    fun isSpeech(frame: ShortArray, count: Int): Boolean

    companion object {
        val AlwaysOn = Vad { _, _ -> true }
    }
}
