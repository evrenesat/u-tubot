package dev.utubot.phone.voice

import ai.onnxruntime.OnnxTensor
import ai.onnxruntime.OrtEnvironment
import ai.onnxruntime.OrtSession
import java.nio.ByteBuffer
import java.nio.ByteOrder

/** Samples per Silero VAD chunk at 16 kHz (32 ms). */
const val SPEECH_CHUNK_SAMPLES = 512

/** The context the model reads in front of each chunk: the last samples of the previous one. */
private const val SPEECH_CONTEXT_SAMPLES = 64
private const val SPEECH_STATE_SIZE = 2 * 128
private const val SPEECH_SAMPLE_RATE = 16_000L

/**
 * Silero VAD (MIT) on onnxruntime: one speech probability (0 to 1) per 512-sample chunk at 16 kHz. The recurrent state and the
 * 64-sample context are kept between chunks, as upstream's `OnnxWrapper` does; [reset] starts a new recording from silence.
 * Feed it whole chunks; [probability] takes exactly [SPEECH_CHUNK_SAMPLES] samples from an array.
 */
class SpeechDetector private constructor(
    private val env: OrtEnvironment,
    private val session: OrtSession,
    private val closer: () -> Unit,
) : AutoCloseable {
    private val inputName = session.inputNames.first { it == "input" }
    private val stateName = session.inputNames.first { it == "state" }
    private val rateName = session.inputNames.first { it == "sr" }
    private val inputBuffer = ByteBuffer.allocateDirect((SPEECH_CONTEXT_SAMPLES + SPEECH_CHUNK_SAMPLES) * Float.SIZE_BYTES)
        .order(ByteOrder.nativeOrder()).asFloatBuffer()
    private val stateBuffer = ByteBuffer.allocateDirect(SPEECH_STATE_SIZE * Float.SIZE_BYTES).order(ByteOrder.nativeOrder()).asFloatBuffer()
    private val rateBuffer = ByteBuffer.allocateDirect(Long.SIZE_BYTES).order(ByteOrder.nativeOrder()).asLongBuffer()
    private val context = FloatArray(SPEECH_CONTEXT_SAMPLES)

    init {
        rateBuffer.put(0, SPEECH_SAMPLE_RATE)
        reset()
    }

    /** Speech probability of one chunk; the first [SPEECH_CHUNK_SAMPLES] samples of [chunk] are read. */
    @Synchronized
    fun probability(chunk: FloatArray): Float {
        require(chunk.size >= SPEECH_CHUNK_SAMPLES) { "A chunk is $SPEECH_CHUNK_SAMPLES samples, got ${chunk.size}" }
        inputBuffer.clear()
        inputBuffer.put(context)
        inputBuffer.put(chunk, 0, SPEECH_CHUNK_SAMPLES)
        inputBuffer.rewind()
        val input = OnnxTensor.createTensor(env, inputBuffer, longArrayOf(1, (SPEECH_CONTEXT_SAMPLES + SPEECH_CHUNK_SAMPLES).toLong()))
        val state = OnnxTensor.createTensor(env, stateBuffer, longArrayOf(2, 1, 128))
        val rate = OnnxTensor.createTensor(env, rateBuffer, longArrayOf())
        try {
            session.run(mapOf(inputName to input, stateName to state, rateName to rate)).use { result ->
                val probability = (result[0] as OnnxTensor).floatBuffer.get(0)
                stateBuffer.clear()
                stateBuffer.put((result[1] as OnnxTensor).floatBuffer)
                stateBuffer.rewind()
                chunk.copyInto(context, 0, SPEECH_CHUNK_SAMPLES - SPEECH_CONTEXT_SAMPLES, SPEECH_CHUNK_SAMPLES)
                return probability
            }
        } finally {
            input.close()
            state.close()
            rate.close()
        }
    }

    /** A new recording: the state and the context go back to silence. */
    @Synchronized
    fun reset() {
        stateBuffer.clear()
        stateBuffer.put(FloatArray(SPEECH_STATE_SIZE))
        stateBuffer.rewind()
        context.fill(0f)
    }

    @Synchronized
    override fun close() = closer()

    companion object {
        fun create(model: ByteArray, env: OrtEnvironment = OrtEnvironment.getEnvironment()): SpeechDetector {
            val options = OrtSession.SessionOptions().apply {
                setIntraOpNumThreads(1)
                setInterOpNumThreads(1)
            }
            val session = env.createSession(model, options)
            return SpeechDetector(env, session) { session.close() }
        }
    }
}
