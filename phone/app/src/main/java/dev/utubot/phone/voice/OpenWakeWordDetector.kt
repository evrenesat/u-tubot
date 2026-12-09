package dev.utubot.phone.voice

import ai.onnxruntime.OrtEnvironment
import ai.onnxruntime.OrtSession
import java.security.MessageDigest

/** One chunk must be scored within its own length, or the detector falls behind the microphone. */
const val CHUNK_BUDGET_MS = 80L
private const val NANOS_PER_MS = 1_000_000L

/** A keyword the detector listens for: its id (what [WakeDetector.detect] reports) and its meta (phrase, thresholds, patience). */
data class WakeKeyword(val meta: WakeWordMeta) {
    val id: String get() = meta.keyword
}

/** A keyword with the bytes of its classifier model. */
class KeywordModel(val meta: WakeWordMeta, val classifier: ByteArray)

/**
 * Wake word detection with openWakeWord on onnxruntime. Frames of any size go in; the mel and embedding features of each
 * 80 ms chunk are computed once and read by one classifier per keyword. A keyword fires on its own patience
 * (`required` of the last `window` chunks at or over the sensitivity's threshold), then has a refractory period without one.
 * The feature buffers are kept across a [reset] (the loop keeps feeding audio through [feed] while it records, transcribes or
 * waits): a reset only forgets the patience history and ignores the next [ZEROED_PREDICTIONS] chunks. Only a cold start
 * ([coldReset], or a new detector) waits until the buffers hold real audio only. Inference runs on the caller's thread and
 * [overruns] counts the chunks that took longer than [CHUNK_BUDGET_MS]; no chunk is dropped.
 */
class OpenWakeWordDetector(
    private val pipeline: ChunkScorer,
    val keywords: List<WakeKeyword>,
    sensitivity: Sensitivity = Sensitivity.Medium,
    private val nanoClock: () -> Long = System::nanoTime,
    private val bargeInThreshold: Float = BARGE_IN_THRESHOLD,
    private val closer: () -> Unit = {},
) : WakeDetector, AutoCloseable {
    /** One keyword, the common case (and the test seam). */
    constructor(
        pipeline: ChunkScorer,
        meta: WakeWordMeta,
        sensitivity: Sensitivity = Sensitivity.Medium,
        nanoClock: () -> Long = System::nanoTime,
        closer: () -> Unit = {},
    ) : this(pipeline, listOf(WakeKeyword(meta)), sensitivity, nanoClock, BARGE_IN_THRESHOLD, closer)

    @Volatile var sensitivity: Sensitivity = sensitivity

    /** The input gain applied to the samples before the models (the user's setting, 0.5 to 4). */
    var gain: Float
        get() = chunker.gain
        set(value) {
            chunker.gain = value
        }

    /** Receives the microphone and score counts for the diagnostics (null when nobody looks). */
    @Volatile var meter: WakeMeter? = null

    private class Decision {
        val recent = ArrayDeque<Boolean>()
        var quietChunks = 0
    }

    init {
        require(keywords.size == pipeline.classifierCount) { "${keywords.size} keywords, ${pipeline.classifierCount} classifiers" }
    }

    private val chunker = AudioChunker()
    private val decisions = keywords.map { Decision() }
    private var suppressChunks = 0
    private val refractoryChunks = keywords.map { (it.meta.refractoryMs.toLong() + CHUNK_BUDGET_MS - 1).toInt() / CHUNK_BUDGET_MS.toInt() }

    /** The first keyword's meta (the phrase the phone shows). */
    val meta: WakeWordMeta get() = keywords.first().meta

    @Volatile final override var overruns = 0
        private set

    /** The score of the first keyword for the latest chunk, before the suppression after a reset (for logs and tests). */
    @Volatile var lastScore = 0f
        private set

    @Volatile var chunks = 0L
        private set

    @Volatile var slowestChunkMs = 0L
        private set

    @Volatile private var bargeIn = false

    override fun setBargeIn(on: Boolean) {
        bargeIn = on
    }

    override fun score(): Float = lastScore

    @Synchronized
    override fun detect(frame: ShortArray): String? {
        var fired: String? = null
        chunker.push(frame) { chunk, _ -> onChunk(chunk, decide = true)?.let { if (fired == null) fired = it } }
        return fired
    }

    @Synchronized
    override fun feed(frame: ShortArray) {
        chunker.push(frame) { chunk, _ -> onChunk(chunk, decide = false) }
    }

    /** Forgets the patience history and ignores the next [ZEROED_PREDICTIONS] chunks; the refractory period and the buffers go on. */
    @Synchronized
    override fun reset() {
        decisions.forEach { it.recent.clear() }
        suppressChunks = ZEROED_PREDICTIONS
    }

    /** A cold start: the audio buffers are emptied and no keyword can fire until they hold real audio again. */
    @Synchronized
    fun coldReset() {
        chunker.reset()
        pipeline.reset()
        decisions.forEach {
            it.recent.clear()
            it.quietChunks = 0
        }
        suppressChunks = 0
    }

    private fun onChunk(chunk: FloatArray, decide: Boolean): String? {
        val started = nanoClock()
        val scores = pipeline.score(chunk)
        val tookMs = (nanoClock() - started) / NANOS_PER_MS
        chunks++
        if (tookMs > slowestChunkMs) slowestChunkMs = tookMs
        if (tookMs > CHUNK_BUDGET_MS) overruns++
        lastScore = scores[0]
        meter?.score(scores.max())
        val suppressed = suppressChunks > 0
        if (suppressed) suppressChunks--
        var fired: String? = null
        for (i in keywords.indices) {
            if (decide(i, scores[i], decide && !suppressed) && fired == null) fired = keywords[i].id
        }
        return fired
    }

    private fun decide(index: Int, score: Float, active: Boolean): Boolean {
        val meta = keywords[index].meta
        val state = decisions[index]
        val refractory = state.quietChunks > 0
        if (refractory) state.quietChunks--
        if (!active || refractory || pipeline.chunksSinceReset <= pipeline.refillChunks(index)) return false
        val threshold = meta.thresholds.of(sensitivity).let { if (bargeIn) maxOf(it, bargeInThreshold) else it }
        state.recent.addLast(score >= threshold)
        while (state.recent.size > meta.patience.window) state.recent.removeFirst()
        if (state.recent.count { it } < meta.patience.required) return false
        state.recent.clear()
        state.quietChunks = refractoryChunks[index]
        return true
    }

    @Synchronized
    override fun close() {
        closer()
    }

    companion object {
        /** One keyword; throws when a file does not load or the classifier does not fit [meta]. */
        fun create(
            meta: WakeWordMeta,
            melspectrogram: ByteArray,
            embedding: ByteArray,
            classifier: ByteArray,
            sensitivity: Sensitivity,
            env: OrtEnvironment = OrtEnvironment.getEnvironment(),
        ): OpenWakeWordDetector =
            create(listOf(KeywordModel(meta, classifier)), melspectrogram, embedding, sensitivity, env)

        /** Several keywords on the same audio: the feature models run once, each keyword adds only its small classifier. */
        fun create(
            models: List<KeywordModel>,
            melspectrogram: ByteArray,
            embedding: ByteArray,
            sensitivity: Sensitivity,
            env: OrtEnvironment = OrtEnvironment.getEnvironment(),
        ): OpenWakeWordDetector {
            models.forEach { check(sha256(it.classifier) == it.meta.sha256) { "The ${it.meta.phrase} model does not match its meta file" } }
            val options = OrtSession.SessionOptions().apply {
                setIntraOpNumThreads(1)
                setInterOpNumThreads(1)
            }
            val sessions = mutableListOf<OrtSession>()
            try {
                val mel = env.createSession(melspectrogram, options).also(sessions::add)
                val emb = env.createSession(embedding, options).also(sessions::add)
                val classifiers = models.map { env.createSession(it.classifier, options).also(sessions::add) }
                val pipeline = OpenWakeWordPipeline(env, mel, emb, classifiers)
                models.forEachIndexed { i, model ->
                    val expected = model.meta.inputShape
                    check(expected.size == 3 && expected[1] == pipeline.windows[i] && expected[2] == EMBEDDING_SIZE) {
                        "The ${model.meta.phrase} model reads ${pipeline.windows[i]} embeddings, its meta file says $expected"
                    }
                }
                return OpenWakeWordDetector(pipeline, models.map { WakeKeyword(it.meta) }, sensitivity, closer = {
                    pipeline.close()
                    sessions.forEach { runCatching { it.close() } }
                    options.close()
                })
            } catch (e: Exception) {
                sessions.forEach { runCatching { it.close() } }
                options.close()
                throw e
            }
        }

        fun sha256(bytes: ByteArray): String =
            MessageDigest.getInstance("SHA-256").digest(bytes).joinToString("") { "%02x".format(it) }
    }
}
