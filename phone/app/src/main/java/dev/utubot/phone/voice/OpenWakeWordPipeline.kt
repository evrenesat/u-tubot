package dev.utubot.phone.voice

import ai.onnxruntime.OnnxTensor
import ai.onnxruntime.OrtEnvironment
import ai.onnxruntime.OrtSession
import ai.onnxruntime.TensorInfo
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.nio.FloatBuffer

const val MEL_BANDS = 32
const val EMBEDDING_SIZE = 96

/** Mel frames the embedding model reads, and the stride between its windows (one 80 ms chunk adds this many mel frames). */
const val EMBEDDING_MEL_FRAMES = 76
const val MEL_FRAMES_PER_CHUNK = 8
private const val MEL_OFFSET = 2f
private const val MEL_SCALE = 10f

/** Predictions that are forced to zero after a reset while the buffers refill, as upstream does. */
const val ZEROED_PREDICTIONS = 5

/** Scores audio chunks one after the other, one score per classifier; the detector's decision logic works on this seam. */
interface ChunkScorer {
    val classifierCount: Int

    /** Chunks after a reset until every buffer the classifier reads holds only real audio. */
    fun refillChunks(classifier: Int): Int
    val chunksSinceReset: Int
    fun reset()

    /**
     * One score (0 to 1) per classifier for this chunk; zero for the first [ZEROED_PREDICTIONS] chunks after a reset.
     * The returned array is reused by the next call.
     */
    fun score(chunk: FloatArray): FloatArray
}

/** A direct float buffer given to onnxruntime without a copy, and a second view to write it through. */
private class Input(env: OrtEnvironment, vararg dims: Long) : AutoCloseable {
    private val buffer: FloatBuffer =
        ByteBuffer.allocateDirect(dims.fold(1L) { a, b -> a * b }.toInt() * Float.SIZE_BYTES).order(ByteOrder.nativeOrder()).asFloatBuffer()
    val writer: FloatBuffer = buffer.duplicate()
    val tensor: OnnxTensor = OnnxTensor.createTensor(env, buffer, dims)
    override fun close() = tensor.close()
}

/**
 * The openWakeWord chain in streaming form, as read from the upstream `AudioFeatures` and `Model.predict`: chunk (with its
 * left context) -> `melspectrogram.onnx` -> `x / 10 + 2` -> the last 76 mel frames -> `embedding_model.onnx` (96 values) ->
 * the last N embeddings -> a classifier, with N read from that classifier's own input shape.
 * The mel and embedding features are computed once per chunk and shared by every classifier (one per keyword).
 * The input tensors, the mel and embedding rings and the score array are allocated once: a chunk allocates only what
 * onnxruntime itself returns.
 */
class OpenWakeWordPipeline(
    private val env: OrtEnvironment,
    private val mel: OrtSession,
    private val embedding: OrtSession,
    private val classifiers: List<OrtSession>,
) : ChunkScorer, AutoCloseable {
    /** How many embeddings each classifier reads. */
    val windows: List<Int>

    private val melName = mel.inputNames.first()
    private val embeddingName = embedding.inputNames.first()
    private val classifierNames = classifiers.map { it.inputNames.first() }
    private val melRing = Array(EMBEDDING_MEL_FRAMES) { FloatArray(MEL_BANDS) }
    private var melHead = 0
    private val embeddingRing: Array<FloatArray>
    private var embeddingHead = 0
    private var predictions = 0
    private val melInputs = HashMap<Int, Input>()
    private val embeddingInput = Input(env, 1, EMBEDDING_MEL_FRAMES.toLong(), MEL_BANDS.toLong(), 1)
    private val classifierInputs: List<Input>
    private val scores: FloatArray

    init {
        require(classifiers.isNotEmpty()) { "At least one classifier is needed" }
        windows = classifiers.map { classifier ->
            val shape = (classifier.inputInfo.values.first().info as TensorInfo).shape
            check(shape.size == 3 && shape[2] == EMBEDDING_SIZE.toLong() && shape[1] > 0) {
                "The classifier input shape ${shape.toList()} is not [1, N, $EMBEDDING_SIZE]"
            }
            shape[1].toInt()
        }
        embeddingRing = Array(windows.max()) { FloatArray(EMBEDDING_SIZE) }
        classifierInputs = windows.map { Input(env, 1, it.toLong(), EMBEDDING_SIZE.toLong()) }
        scores = FloatArray(classifiers.size)
        reset()
    }

    override val classifierCount: Int get() = classifiers.size

    /** The mel buffer must fill first, then a whole window of embeddings. */
    override fun refillChunks(classifier: Int): Int =
        (EMBEDDING_MEL_FRAMES + MEL_FRAMES_PER_CHUNK - 1) / MEL_FRAMES_PER_CHUNK + windows[classifier] - 1

    override val chunksSinceReset: Int get() = predictions

    override fun reset() {
        melRing.forEach { it.fill(1f) }
        melHead = 0
        embeddingRing.forEach { it.fill(0f) }
        embeddingHead = 0
        predictions = 0
    }

    override fun score(chunk: FloatArray): FloatArray {
        appendMel(chunk)
        appendEmbedding()
        predictions++
        if (predictions <= ZEROED_PREDICTIONS) {
            scores.fill(0f)
        } else {
            for (i in scores.indices) scores[i] = classify(i)
        }
        return scores
    }

    private fun appendMel(chunk: FloatArray) {
        val input = melInputs.getOrPut(chunk.size) { Input(env, 1, chunk.size.toLong()) }
        input.writer.clear()
        input.writer.put(chunk)
        mel.run(mapOf(melName to input.tensor)).use { result ->
            val tensor = result[0] as OnnxTensor
            val frames = tensor.info.shape.let { it[it.size - 2].toInt() }
            val flat = tensor.floatBuffer
            repeat(frames) {
                val row = melRing[melHead]
                for (b in 0 until MEL_BANDS) row[b] = flat.get() / MEL_SCALE + MEL_OFFSET
                melHead = (melHead + 1) % EMBEDDING_MEL_FRAMES
            }
        }
    }

    private fun appendEmbedding() {
        val writer = embeddingInput.writer
        writer.clear()
        for (i in 0 until EMBEDDING_MEL_FRAMES) writer.put(melRing[(melHead + i) % EMBEDDING_MEL_FRAMES])
        embedding.run(mapOf(embeddingName to embeddingInput.tensor)).use { result ->
            (result[0] as OnnxTensor).floatBuffer.get(embeddingRing[embeddingHead])
            embeddingHead = (embeddingHead + 1) % embeddingRing.size
        }
    }

    private fun classify(index: Int): Float {
        val window = windows[index]
        val input = classifierInputs[index]
        input.writer.clear()
        for (i in 0 until window) input.writer.put(embeddingRing[(embeddingHead - window + i + embeddingRing.size) % embeddingRing.size])
        classifiers[index].run(mapOf(classifierNames[index] to input.tensor)).use { result ->
            return (result[0] as OnnxTensor).floatBuffer.get(0)
        }
    }

    override fun close() {
        melInputs.values.forEach { it.close() }
        embeddingInput.close()
        classifierInputs.forEach { it.close() }
    }
}
