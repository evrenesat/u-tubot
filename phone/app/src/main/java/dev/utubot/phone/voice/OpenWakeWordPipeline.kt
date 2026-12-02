package dev.utubot.phone.voice

import ai.onnxruntime.OnnxTensor
import ai.onnxruntime.OrtEnvironment
import ai.onnxruntime.OrtSession
import ai.onnxruntime.TensorInfo
import java.nio.FloatBuffer

const val MEL_BANDS = 32
const val EMBEDDING_SIZE = 96

/** Mel frames the embedding model reads, and the stride between its windows (one 80 ms chunk adds this many mel frames). */
const val EMBEDDING_MEL_FRAMES = 76
const val MEL_FRAMES_PER_CHUNK = 8
private const val MEL_BUFFER_FRAMES = 970
private const val EMBEDDING_BUFFER_FRAMES = 120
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

    /** One score (0 to 1) per classifier for this chunk; zero for the first [ZEROED_PREDICTIONS] chunks after a reset. */
    fun score(chunk: FloatArray): FloatArray
}

/**
 * The openWakeWord chain in streaming form, as read from the upstream `AudioFeatures` and `Model.predict`: chunk (with its
 * left context) -> `melspectrogram.onnx` -> `x / 10 + 2` -> the last 76 mel frames -> `embedding_model.onnx` (96 values) ->
 * the last N embeddings -> a classifier, with N read from that classifier's own input shape.
 * The mel and embedding features are computed once per chunk and shared by every classifier (one per keyword).
 */
class OpenWakeWordPipeline(
    private val env: OrtEnvironment,
    private val mel: OrtSession,
    private val embedding: OrtSession,
    private val classifiers: List<OrtSession>,
) : ChunkScorer {
    /** How many embeddings each classifier reads. */
    val windows: List<Int>

    private val melName = mel.inputNames.first()
    private val embeddingName = embedding.inputNames.first()
    private val classifierNames = classifiers.map { it.inputNames.first() }
    private val melFrames = ArrayDeque<FloatArray>()
    private val embeddings = ArrayDeque<FloatArray>()
    private var predictions = 0
    private val embeddingKeep: Int

    init {
        require(classifiers.isNotEmpty()) { "At least one classifier is needed" }
        windows = classifiers.map { classifier ->
            val shape = (classifier.inputInfo.values.first().info as TensorInfo).shape
            check(shape.size == 3 && shape[2] == EMBEDDING_SIZE.toLong() && shape[1] > 0) {
                "The classifier input shape ${shape.toList()} is not [1, N, $EMBEDDING_SIZE]"
            }
            shape[1].toInt()
        }
        embeddingKeep = maxOf(EMBEDDING_BUFFER_FRAMES, windows.max())
        reset()
    }

    override val classifierCount: Int get() = classifiers.size

    /** The mel buffer must fill first, then a whole window of embeddings. */
    override fun refillChunks(classifier: Int): Int =
        (EMBEDDING_MEL_FRAMES + MEL_FRAMES_PER_CHUNK - 1) / MEL_FRAMES_PER_CHUNK + windows[classifier] - 1

    override val chunksSinceReset: Int get() = predictions

    override fun reset() {
        melFrames.clear()
        repeat(EMBEDDING_MEL_FRAMES) { melFrames.addLast(FloatArray(MEL_BANDS) { 1f }) }
        embeddings.clear()
        repeat(windows.max()) { embeddings.addLast(FloatArray(EMBEDDING_SIZE)) }
        predictions = 0
    }

    override fun score(chunk: FloatArray): FloatArray {
        appendMel(chunk)
        appendEmbedding()
        predictions++
        if (predictions <= ZEROED_PREDICTIONS) return FloatArray(classifiers.size)
        return FloatArray(classifiers.size) { classify(it) }
    }

    private fun appendMel(chunk: FloatArray) {
        OnnxTensor.createTensor(env, FloatBuffer.wrap(chunk), longArrayOf(1, chunk.size.toLong())).use { input ->
            mel.run(mapOf(melName to input)).use { result ->
                val tensor = result[0] as OnnxTensor
                val frames = tensor.info.shape.let { it[it.size - 2].toInt() }
                val flat = tensor.floatBuffer
                repeat(frames) {
                    val row = FloatArray(MEL_BANDS)
                    for (b in 0 until MEL_BANDS) row[b] = flat.get() / MEL_SCALE + MEL_OFFSET
                    melFrames.addLast(row)
                }
            }
        }
        while (melFrames.size > MEL_BUFFER_FRAMES) melFrames.removeFirst()
    }

    private fun appendEmbedding() {
        val flat = FloatArray(EMBEDDING_MEL_FRAMES * MEL_BANDS)
        val start = melFrames.size - EMBEDDING_MEL_FRAMES
        for (i in 0 until EMBEDDING_MEL_FRAMES) System.arraycopy(melFrames[start + i], 0, flat, i * MEL_BANDS, MEL_BANDS)
        val shape = longArrayOf(1, EMBEDDING_MEL_FRAMES.toLong(), MEL_BANDS.toLong(), 1)
        OnnxTensor.createTensor(env, FloatBuffer.wrap(flat), shape).use { input ->
            embedding.run(mapOf(embeddingName to input)).use { result ->
                val out = FloatArray(EMBEDDING_SIZE)
                (result[0] as OnnxTensor).floatBuffer.get(out)
                embeddings.addLast(out)
            }
        }
        while (embeddings.size > embeddingKeep) embeddings.removeFirst()
    }

    private fun classify(index: Int): Float {
        val window = windows[index]
        val flat = FloatArray(window * EMBEDDING_SIZE)
        val start = embeddings.size - window
        for (i in 0 until window) System.arraycopy(embeddings[start + i], 0, flat, i * EMBEDDING_SIZE, EMBEDDING_SIZE)
        val shape = longArrayOf(1, window.toLong(), EMBEDDING_SIZE.toLong())
        OnnxTensor.createTensor(env, FloatBuffer.wrap(flat), shape).use { input ->
            classifiers[index].run(mapOf(classifierNames[index] to input)).use { result ->
                return (result[0] as OnnxTensor).floatBuffer.get(0)
            }
        }
    }
}
