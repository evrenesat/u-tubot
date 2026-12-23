package dev.utubot.phone.voice

import ai.onnxruntime.OrtEnvironment
import ai.onnxruntime.OrtSession
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder

/** Test inputs: the models the build fetched (`fetchWakewordModels`), the committed meta file and the parity clips. */
private const val RIFF_HEADER_BYTES = 12
private const val CHUNK_HEADER_BYTES = 8

object WakeWordFixtures {
    val modelsDir = File(System.getProperty("wakeword.models") ?: error("wakeword.models not set"))
    val metaDir = File(System.getProperty("wakeword.meta") ?: error("wakeword.meta not set"))
    val meta: WakeWordMeta = WakeWordMeta.parse(File(metaDir, DEFAULT_WAKE_META).readText())
    val env: OrtEnvironment = OrtEnvironment.getEnvironment()

    private fun resource(name: String): File =
        File((javaClass.classLoader.getResource("wakeword/$name") ?: error("missing test resource wakeword/$name")).toURI())

    val expected: JsonObject = Json.parseToJsonElement(resource("expected_scores.json").readText()).jsonObject

    fun model(name: String): ByteArray = File(modelsDir, name).readBytes()

    fun pipeline(): Pair<OpenWakeWordPipeline, List<OrtSession>> {
        val options = OrtSession.SessionOptions().apply { setIntraOpNumThreads(1); setInterOpNumThreads(1) }
        val sessions = listOf(
            env.createSession(model(meta.featureModels.melspectrogram), options),
            env.createSession(model(meta.featureModels.embedding), options),
            env.createSession(model(meta.model), options),
        )
        return OpenWakeWordPipeline(env, sessions[0], sessions[1], listOf(sessions[2])) to sessions
    }

    fun detector(sensitivity: Sensitivity = Sensitivity.Medium, clock: () -> Long = System::nanoTime): OpenWakeWordDetector {
        val (pipeline, sessions) = pipeline()
        return OpenWakeWordDetector(pipeline, meta, sensitivity, clock) { sessions.forEach { it.close() } }
    }

    fun clips(): List<String> = expected["clips"]!!.jsonObject.keys.toList()

    fun scores(clip: String, key: String): List<Float> =
        expected["clips"]!!.jsonObject[clip]!!.jsonObject[key]!!.jsonArray.map { it.jsonPrimitive.content.toFloat() }

    /** The clip as upstream's `predict_clip` feeds it: one second of silence on each side. */
    fun paddedSamples(clip: String, padSeconds: Int = 1): ShortArray {
        val bytes = resource(clip).readBytes()
        val buffer = ByteBuffer.wrap(bytes).order(ByteOrder.LITTLE_ENDIAN)
        var at = RIFF_HEADER_BYTES
        while (String(bytes, at, 4) != "data") at += CHUNK_HEADER_BYTES + buffer.getInt(at + 4)
        val size = buffer.getInt(at + 4)
        buffer.position(at + CHUNK_HEADER_BYTES)
        val pcm = ShortArray(size / 2) { buffer.short }
        val pad = padSeconds * 16_000
        return ShortArray(pad) + pcm + ShortArray(pad)
    }
}
