package dev.utubot.phone.voice

/** The wake-word models work on 80 ms chunks of 16 kHz audio. */
const val CHUNK_SAMPLES = 1280

/** Samples of the audio before a chunk that the mel model also gets (three 10 ms hops). */
const val CONTEXT_SAMPLES = 480

/**
 * Builds [CHUNK_SAMPLES]-sample chunks out of capture frames of any size. Every chunk handed to the callback is the
 * chunk preceded by up to [CONTEXT_SAMPLES] samples of the audio before it (none for the first chunk after a reset),
 * as floats holding the PCM16 values, which is what the mel model takes.
 */
class AudioChunker {
    private val pending = ShortArray(CHUNK_SAMPLES)
    private var filled = 0
    private val history = ShortArray(CONTEXT_SAMPLES)
    private var historyLength = 0

    fun push(frame: ShortArray, count: Int = frame.size, onChunk: (FloatArray, Int) -> Unit) {
        var offset = 0
        while (offset < count) {
            val take = minOf(CHUNK_SAMPLES - filled, count - offset)
            System.arraycopy(frame, offset, pending, filled, take)
            filled += take
            offset += take
            if (filled == CHUNK_SAMPLES) {
                emit(onChunk)
                filled = 0
            }
        }
    }

    fun reset() {
        filled = 0
        historyLength = 0
    }

    private fun emit(onChunk: (FloatArray, Int) -> Unit) {
        val out = FloatArray(historyLength + CHUNK_SAMPLES)
        for (i in 0 until historyLength) out[i] = history[i].toFloat()
        for (i in 0 until CHUNK_SAMPLES) out[historyLength + i] = pending[i].toFloat()
        onChunk(out, historyLength)
        val total = historyLength + CHUNK_SAMPLES
        val keep = minOf(CONTEXT_SAMPLES, total)
        val merged = ShortArray(keep)
        for (i in 0 until keep) {
            val index = total - keep + i
            merged[i] = if (index < historyLength) history[index] else pending[index - historyLength]
        }
        System.arraycopy(merged, 0, history, 0, keep)
        historyLength = keep
    }
}
