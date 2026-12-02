package dev.utubot.phone.voice

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import kotlin.math.abs

/** The Kotlin pipeline against scores from the upstream Python package (`phone/scripts/wakeword_parity_fixture.py`). */
class OpenWakeWordParityTest {
    private val tolerance = 1e-3f

    /** Upstream's start state holds seeded random noise embeddings, which only matter until they have left the window. */
    private val converged = 40

    private fun kotlinScores(clip: String, frame: Int): List<Float> {
        val (pipeline, sessions) = WakeWordFixtures.pipeline()
        try {
            val chunker = AudioChunker()
            val scores = mutableListOf<Float>()
            val samples = WakeWordFixtures.paddedSamples(clip)
            var at = 0
            while (at < samples.size) {
                val n = minOf(frame, samples.size - at)
                chunker.push(samples.copyOfRange(at, at + n)) { chunk, _ -> scores += pipeline.score(chunk)[0] }
                at += n
            }
            return scores
        } finally {
            sessions.forEach { it.close() }
        }
    }

    @Test
    fun scoresMatchUpstreamOnEveryClipFromTheSameStartState() {
        var worst = 0f
        for (clip in WakeWordFixtures.clips()) {
            val expected = WakeWordFixtures.scores(clip, "scores_zero_init")
            val actual = kotlinScores(clip, TEST_FRAME_SAMPLES)
            assertTrue("$clip: ${actual.size} chunks, upstream ${expected.size}", actual.size >= expected.size)
            expected.forEachIndexed { i, e ->
                val diff = abs(actual[i] - e)
                worst = maxOf(worst, diff)
                assertEquals("$clip chunk $i", e, actual[i], tolerance)
            }
        }
        println("PARITY same start state: worst abs diff $worst over ${WakeWordFixtures.clips().size} clips, tolerance $tolerance")
    }

    @Test
    fun scoresMatchUpstreamWithItsRandomStartStateOnceTheBuffersHaveRefilled() {
        var worst = 0f
        for (clip in WakeWordFixtures.clips()) {
            val expected = WakeWordFixtures.scores(clip, "scores")
            val actual = kotlinScores(clip, CAPTURE_SAMPLES)
            for (i in converged until expected.size) {
                worst = maxOf(worst, abs(actual[i] - expected[i]))
                assertEquals("$clip chunk $i", expected[i], actual[i], tolerance)
            }
        }
        println("PARITY upstream random start: worst abs diff $worst from chunk $converged")
    }

    @Test
    fun theFirstFivePredictionsAfterAResetAreZero() {
        val (pipeline, sessions) = WakeWordFixtures.pipeline()
        try {
            val loud = FloatArray(CHUNK_SAMPLES) { if (it % 2 == 0) 8000f else -8000f }
            repeat(2) {
                val scores = List(ZEROED_PREDICTIONS + 3) { pipeline.score(loud)[0] }
                assertTrue(scores.take(ZEROED_PREDICTIONS).all { s -> s == 0f })
                pipeline.reset()
                assertEquals(0, pipeline.chunksSinceReset)
            }
        } finally {
            sessions.forEach { it.close() }
        }
    }

    @Test
    fun theClassifierWindowIsReadFromTheModelInput() {
        val (pipeline, sessions) = WakeWordFixtures.pipeline()
        try {
            assertEquals(WakeWordFixtures.meta.inputShape[1], pipeline.windows[0])
            assertEquals("mel buffer, then a whole window of embeddings", 10 + pipeline.windows[0] - 1, pipeline.refillChunks(0))
        } finally {
            sessions.forEach { it.close() }
        }
    }

    private fun triggers(clip: String, sensitivity: Sensitivity): Int {
        val detector = WakeWordFixtures.detector(sensitivity)
        try {
            var n = 0
            val samples = WakeWordFixtures.paddedSamples(clip)
            var at = 0
            while (at < samples.size) {
                val size = minOf(TEST_FRAME_SAMPLES, samples.size - at)
                if (detector.detect(samples.copyOfRange(at, at + size)) == KEYWORD_ASK) n++
                at += size
            }
            return n
        } finally {
            detector.close()
        }
    }

    @Test
    fun theDetectorTriggersOnHeyJarvisAndNotOnOtherSoundsAtMediumSensitivity() {
        assertEquals(1, triggers("hey_jarvis.wav", Sensitivity.Medium))
        assertEquals(1, triggers("hey_jarvis_slow.wav", Sensitivity.Medium))
        assertEquals(0, triggers("other_speech.wav", Sensitivity.Medium))
        assertEquals(0, triggers("noise.wav", Sensitivity.Medium))
        assertEquals("a look-alike phrase stays under the threshold", 0, triggers("lookalike.wav", Sensitivity.Medium))
    }

    @Test
    fun aSlowChunkCountsAsAnOverrun() {
        var tick = 0L
        val detector = WakeWordFixtures.detector(clock = { tick += (CHUNK_BUDGET_MS + 1) * 1_000_000L; tick })
        detector.detect(ShortArray(CHUNK_SAMPLES * 3))
        assertEquals(3, detector.overruns)
        assertEquals(3L, detector.chunks)
        detector.close()
    }

    @Test
    fun twoKeywordsOnTheRealModelsShareOneFeaturePass() {
        val meta = WakeWordFixtures.meta
        val second = meta.copy(phrase = "second", keyword = "second")
        val models = listOf(meta, second).map { KeywordModel(it, WakeWordFixtures.model(meta.model)) }
        val detector = OpenWakeWordDetector.create(models, WakeWordFixtures.model(meta.featureModels.melspectrogram), WakeWordFixtures.model(meta.featureModels.embedding), Sensitivity.Medium)
        val single = WakeWordFixtures.detector()
        val samples = WakeWordFixtures.paddedSamples("hey_jarvis.wav")
        val seen = mutableListOf<String?>()
        val seenSingle = mutableListOf<String?>()
        var at = 0
        while (at < samples.size) {
            val size = minOf(TEST_FRAME_SAMPLES, samples.size - at)
            val frame = samples.copyOfRange(at, at + size)
            seen += detector.detect(frame)
            seenSingle += single.detect(frame)
            at += size
        }
        assertEquals(seenSingle, seen.map { it?.let { KEYWORD_ASK } })
        assertEquals("both fire together; the first is reported", listOf(KEYWORD_ASK), seen.filterNotNull())
        detector.close()
        single.close()
    }
}
