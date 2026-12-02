package dev.utubot.phone.voice

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder
import kotlin.math.abs

/** The Silero VAD probabilities against the upstream `silero-vad` 5.1.2 package (`phone/scripts/vad_parity_fixture.py`). */
class SpeechDetectorTest {
    private val tolerance = 1e-3f

    private val silero: ByteArray by lazy { WakeWordFixtures.model("silero_vad.onnx") }

    private fun resource(name: String): File =
        File((javaClass.classLoader.getResource("vad/$name") ?: error("missing test resource vad/$name")).toURI())

    private fun samples(name: String): ShortArray {
        val bytes = resource(name).readBytes()
        val buffer = ByteBuffer.wrap(bytes).order(ByteOrder.LITTLE_ENDIAN)
        var at = 12
        while (String(bytes, at, 4) != "data") at += 8 + buffer.getInt(at + 4)
        val size = buffer.getInt(at + 4)
        buffer.position(at + 8)
        return ShortArray(size / 2) { buffer.short }
    }

    private fun floats(samples: ShortArray, from: Int): FloatArray =
        FloatArray(SPEECH_CHUNK_SAMPLES) { samples[from + it] / 32768f }

    private fun probabilities(samples: ShortArray, detector: SpeechDetector): List<Float> {
        val out = mutableListOf<Float>()
        var at = 0
        while (at + SPEECH_CHUNK_SAMPLES <= samples.size) {
            out += detector.probability(floats(samples, at))
            at += SPEECH_CHUNK_SAMPLES
        }
        return out
    }

    @Test
    fun probabilitiesMatchUpstreamChunkByChunk() {
        val expected = Json.parseToJsonElement(resource("expected_probabilities.json").readText()).jsonObject
        val upstream = expected["probabilities"]!!.jsonArray.map { it.jsonPrimitive.content.toFloat() }
        val detector = SpeechDetector.create(silero)
        try {
            val actual = probabilities(samples(expected["clip"]!!.jsonPrimitive.content), detector)
            assertEquals(upstream.size, actual.size)
            var worst = 0f
            upstream.forEachIndexed { i, e ->
                worst = maxOf(worst, abs(actual[i] - e))
                assertEquals("chunk $i", e, actual[i], tolerance)
            }
            println("PARITY silero vad: worst abs diff $worst over ${upstream.size} chunks, tolerance $tolerance")
        } finally {
            detector.close()
        }
    }

    @Test
    fun speechIsSeparatedFromSilenceAndTheProbabilityIsBounded() {
        val detector = SpeechDetector.create(silero)
        try {
            val probs = probabilities(samples("speech_like.wav"), detector)
            assertTrue(probs.all { it in 0f..1f })
            assertTrue("speech peak ${probs.max()}", probs.max() > 0.5f)
            assertTrue("silence start ${probs.take(5)}", probs.take(5).all { it < 0.2f })
        } finally {
            detector.close()
        }
    }

    @Test
    fun resetReturnsTheDetectorToItsStartState() {
        val detector = SpeechDetector.create(silero)
        try {
            val clip = samples("speech_like.wav")
            val first = probabilities(clip, detector)
            detector.reset()
            val second = probabilities(clip, detector)
            first.zip(second).forEachIndexed { i, (a, b) -> assertEquals("chunk $i", a, b, 0f) }
        } finally {
            detector.close()
        }
    }

    @Test
    fun aChunkNeedsItsFullLength() {
        val detector = SpeechDetector.create(silero)
        try {
            var refused = false
            try {
                detector.probability(FloatArray(SPEECH_CHUNK_SAMPLES - 1))
            } catch (e: IllegalArgumentException) {
                refused = true
            }
            assertTrue(refused)
        } finally {
            detector.close()
        }
    }
}
