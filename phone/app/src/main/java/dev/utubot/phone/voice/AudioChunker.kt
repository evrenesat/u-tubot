package dev.utubot.phone.voice

/** The wake-word models work on 80 ms chunks of 16 kHz audio. */
const val CHUNK_SAMPLES = 1280

private const val PCM_MIN = -32768f
private const val PCM_MAX = 32767f

/** Samples of the audio before a chunk that the mel model also gets (three 10 ms hops). */
const val CONTEXT_SAMPLES = 480

/**
 * Builds [CHUNK_SAMPLES]-sample chunks out of capture frames of any size. Every chunk handed to the callback is the
 * chunk preceded by up to [CONTEXT_SAMPLES] samples of the audio before it (none for the first chunk after a reset),
 * as floats holding the PCM16 values (not normalised to -1..1: the mel model takes the int16 scale), times [gain] and clamped
 * to the PCM16 range. The array is reused: read it inside the callback.
 */
class AudioChunker {
    /** The input gain (the user's setting, 0.5 to 4): applied to every sample before the models see it. */
    @Volatile var gain = 1f

    private val pending = ShortArray(CHUNK_SAMPLES)
    private var filled = 0
    private val history = ShortArray(CONTEXT_SAMPLES)
    private var historyLength = 0
    private val first = FloatArray(CHUNK_SAMPLES)
    private val withContext = FloatArray(CONTEXT_SAMPLES + CHUNK_SAMPLES)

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

    private fun scaled(sample: Short): Float = (sample * gain).coerceIn(PCM_MIN, PCM_MAX)

    private fun emit(onChunk: (FloatArray, Int) -> Unit) {
        val out = if (historyLength == 0) first else withContext
        for (i in 0 until historyLength) out[i] = scaled(history[i])
        for (i in 0 until CHUNK_SAMPLES) out[historyLength + i] = scaled(pending[i])
        onChunk(out, historyLength)
        System.arraycopy(pending, CHUNK_SAMPLES - CONTEXT_SAMPLES, history, 0, CONTEXT_SAMPLES)
        historyLength = CONTEXT_SAMPLES
    }
}
