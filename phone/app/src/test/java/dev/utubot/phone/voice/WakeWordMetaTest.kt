package dev.utubot.phone.voice

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

class WakeWordMetaTest {
    private val meta = WakeWordFixtures.meta
    private val lock = Json.parseToJsonElement(File(System.getProperty("user.dir"), "../wakeword/models.lock.json").readText()).jsonObject

    @Test
    fun theMetaNamesThePhraseVersionLicenceAndInputShape() {
        assertEquals("hey jarvis", meta.phrase)
        assertEquals("0.1", meta.version)
        assertEquals("CC-BY-NC-SA-4.0", meta.licence)
        assertEquals(listOf(1, 16, 96), meta.inputShape)
    }

    @Test
    fun theSensitivityLevelsMapToTheAgreedThresholds() {
        assertEquals(0.6f, meta.thresholds.low, 0f)
        assertEquals(0.4f, meta.thresholds.medium, 0f)
        assertEquals(0.25f, meta.thresholds.high, 0f)
        assertEquals(0.6f, meta.thresholds.of(Sensitivity.Low), 0f)
        assertEquals(0.4f, meta.thresholds.of(Sensitivity.Medium), 0f)
        assertEquals(0.25f, meta.thresholds.of(Sensitivity.High), 0f)
    }

    @Test
    fun theMetaHashIsTheLockedHashOfTheModel() {
        val locked = lock["models"]!!.jsonArray.associate { it.jsonObject["file"]!!.jsonPrimitive.content to it.jsonObject["sha256"]!!.jsonPrimitive.content }
        assertEquals(locked[meta.model], meta.sha256)
        assertTrue(locked.containsKey(meta.featureModels.melspectrogram) && locked.containsKey(meta.featureModels.embedding))
    }

    @Test
    fun everyFetchedModelMatchesItsPinnedHash() {
        for (m in lock["models"]!!.jsonArray) {
            val file = m.jsonObject["file"]!!.jsonPrimitive.content
            assertEquals(file, m.jsonObject["sha256"]!!.jsonPrimitive.content, OpenWakeWordDetector.sha256(WakeWordFixtures.model(file)))
        }
    }

    @Test
    fun noModelWithAnNcOrUnconfirmedLicenceIsCommitted() {
        val assets = File(System.getProperty("wakeword.meta"))
        assertFalse("models are fetched at build time, never committed", assets.listFiles().orEmpty().any { it.name.endsWith(".onnx") })
        val licences = lock["models"]!!.jsonArray.associate {
            it.jsonObject["file"]!!.jsonPrimitive.content to it.jsonObject["licence"]!!.jsonPrimitive.content
        }
        assertEquals(listOf("silero_vad.onnx"), licences.filterValues { it == "MIT" }.keys.toList())
        assertTrue(licences.values.none { it == "Apache-2.0" })
    }

    @Test
    fun aClassifierThatDoesNotMatchItsMetaIsRefused() {
        val bad = meta.copy(sha256 = "00")
        val failure = runCatching {
            OpenWakeWordDetector.create(bad, WakeWordFixtures.model(meta.featureModels.melspectrogram), WakeWordFixtures.model(meta.featureModels.embedding), WakeWordFixtures.model(meta.model), Sensitivity.Medium)
        }.exceptionOrNull()
        assertTrue(failure is IllegalStateException)
    }

    @Test
    fun createBuildsAWorkingDetectorFromTheAssetBytes() {
        val detector = OpenWakeWordDetector.create(meta, WakeWordFixtures.model(meta.featureModels.melspectrogram), WakeWordFixtures.model(meta.featureModels.embedding), WakeWordFixtures.model(meta.model), Sensitivity.Low)
        assertEquals(Sensitivity.Low, detector.sensitivity)
        assertNull(detector.detect(ShortArray(CHUNK_SAMPLES)))
        detector.close()
    }
}
