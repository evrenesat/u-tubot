package dev.utubot.phone.voice

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

internal class ScriptedScorer(var scores: ArrayDeque<Float>, val refill: Int = 0, val second: ArrayDeque<Float>? = null) : ChunkScorer {
    override var chunksSinceReset = 0
    var resets = 0
    val seen = mutableListOf<FloatArray>()
    override val classifierCount: Int get() = if (second == null) 1 else 2
    override fun refillChunks(classifier: Int) = refill
    override fun reset() { chunksSinceReset = 0; resets++ }
    override fun score(chunk: FloatArray): FloatArray {
        seen += chunk.copyOf()
        chunksSinceReset++
        val first = scores.removeFirstOrNull() ?: 0f
        return if (second == null) floatArrayOf(first) else floatArrayOf(first, second.removeFirstOrNull() ?: 0f)
    }
}

class OpenWakeWordDetectorTest {
    private val meta = WakeWordMeta.parse(java.io.File(System.getProperty("wakeword.meta"), DEFAULT_WAKE_META).readText())
    private val chunk = ShortArray(CHUNK_SAMPLES)

    private fun run(scorer: ScriptedScorer, sensitivity: Sensitivity = Sensitivity.Medium, onDetector: (OpenWakeWordDetector) -> Unit = {}): List<Int> {
        val detector = OpenWakeWordDetector(scorer, meta, sensitivity)
        onDetector(detector)
        val fired = mutableListOf<Int>()
        var i = 0
        while (scorer.scores.isNotEmpty()) {
            if (detector.detect(chunk) != null) fired += i
            i++
        }
        return fired
    }

    private val high = meta.thresholds.medium + 0.1f
    private val low = meta.thresholds.medium - 0.1f

    @Test
    fun thresholdsAndPatienceComeFromTheMeta() {
        assertEquals(2, meta.patience.required)
        assertEquals(3, meta.patience.window)
        assertTrue(meta.thresholds.low > meta.thresholds.medium && meta.thresholds.medium > meta.thresholds.high)
    }

    @Test
    fun twoHighScoresInThreeChunksTrigger() {
        assertEquals(listOf(3), run(ScriptedScorer(ArrayDeque(listOf(low, high, low, high)))))
        assertEquals("one high score alone does not", emptyList<Int>(), run(ScriptedScorer(ArrayDeque(listOf(low, low, high, low, low, low)))))
        assertEquals("two apart by more than the window do not", emptyList<Int>(), run(ScriptedScorer(ArrayDeque(listOf(high, low, low, high, low, low)))))
    }

    @Test
    fun afterATriggerTheRefractoryPeriodIsQuiet() {
        val refractory = meta.refractoryMs / CHUNK_BUDGET_MS.toInt()
        val scores = ArrayDeque(List(2 + refractory + 6) { high })
        val fired = run(ScriptedScorer(scores))
        assertEquals(1, fired.first() )
        assertTrue("next trigger only after ${refractory} quiet chunks: $fired", fired[1] - fired[0] > refractory)
    }

    @Test
    fun scoresAreSuppressedUntilTheBuffersRefill() {
        val scorer = ScriptedScorer(ArrayDeque(List(30) { high }), refill = 25)
        val fired = run(scorer)
        assertEquals("first possible trigger is the second chunk past the refill", listOf(26), fired.take(1))
    }

    @Test
    fun resetForgetsTheHistoryAndIgnoresTheNextFewChunksButKeepsTheBuffers() {
        val scorer = ScriptedScorer(ArrayDeque(listOf(high)))
        val detector = OpenWakeWordDetector(scorer, meta)
        assertNull(detector.detect(chunk))
        detector.reset()
        assertEquals("the audio buffers are not emptied", 0, scorer.resets)
        scorer.scores = ArrayDeque(List(ZEROED_PREDICTIONS + 1) { high })
        repeat(ZEROED_PREDICTIONS) { assertNull("ignored right after a reset", detector.detect(chunk)) }
        assertNull("the high score before the reset does not count: one is not enough", detector.detect(chunk))
        scorer.scores = ArrayDeque(listOf(high))
        assertEquals("two real ones in a row fire", KEYWORD_ASK, detector.detect(chunk))
    }

    @Test
    fun aFollowUpRightAfterAResetFiresAfterOnlyTheShortSuppression() {
        val scorer = ScriptedScorer(ArrayDeque(), refill = 25)
        val detector = OpenWakeWordDetector(scorer, meta)
        repeat(30) { detector.feed(chunk) }
        detector.reset()
        scorer.scores = ArrayDeque(List(ZEROED_PREDICTIONS + 2) { high })
        val fired = List(ZEROED_PREDICTIONS + 2) { detector.detect(chunk) }
        assertEquals("no 25-chunk wait: it fires on the seventh chunk", ZEROED_PREDICTIONS + 1, fired.indexOfFirst { it != null })
    }

    @Test
    fun aColdResetEmptiesTheBuffersAndWaitsForTheFullRefill() {
        val scorer = ScriptedScorer(ArrayDeque(), refill = 25)
        val detector = OpenWakeWordDetector(scorer, meta)
        repeat(30) { detector.feed(chunk) }
        detector.coldReset()
        assertEquals(1, scorer.resets)
        scorer.scores = ArrayDeque(List(30) { high })
        val fired = List(30) { detector.detect(chunk) }
        assertEquals(listOf(26), listOf(fired.indexOfFirst { it != null }))
    }

    @Test
    fun feedKeepsTheBuffersCurrentButNeverFires() {
        val scorer = ScriptedScorer(ArrayDeque(List(10) { high }))
        val detector = OpenWakeWordDetector(scorer, meta)
        repeat(10) { detector.feed(chunk) }
        assertEquals(10L, detector.chunks)
        assertEquals(10, scorer.chunksSinceReset)
        scorer.scores = ArrayDeque(listOf(high))
        assertNull("what was fed left no patience history", detector.detect(chunk))
    }

    @Test
    fun theRefractoryPeriodRunsDuringFeedAndSurvivesAReset() {
        val refractory = meta.refractoryMs / CHUNK_BUDGET_MS.toInt()
        val scorer = ScriptedScorer(ArrayDeque(listOf(high, high)))
        val detector = OpenWakeWordDetector(scorer, meta)
        detector.detect(chunk)
        assertEquals(KEYWORD_ASK, detector.detect(chunk))
        detector.reset()
        scorer.scores = ArrayDeque(List(refractory + 20) { high })
        val fired = List(refractory + 20) { detector.detect(chunk) }
        assertTrue("quiet for the 2 s since the trigger, then the 5 suppressed ones", fired.indexOfFirst { it != null } >= refractory - 1)
    }

    @Test
    fun sensitivityMovesTheThreshold() {
        val between = (meta.thresholds.medium + meta.thresholds.high) / 2
        val scores = List(6) { between }
        assertEquals(emptyList<Int>(), run(ScriptedScorer(ArrayDeque(scores)), Sensitivity.Medium))
        assertTrue(run(ScriptedScorer(ArrayDeque(scores)), Sensitivity.High).isNotEmpty())
    }

    @Test
    fun whileTheAppSpeaksOnlyAClearScoreCounts() {
        val clear = BARGE_IN_THRESHOLD + 0.05f
        val medium = (meta.thresholds.medium + BARGE_IN_THRESHOLD) / 2
        assertTrue(run(ScriptedScorer(ArrayDeque(List(5) { medium }))) { }.isNotEmpty())
        assertEquals(emptyList<Int>(), run(ScriptedScorer(ArrayDeque(List(5) { medium }))) { it.setBargeIn(true) })
        assertTrue(run(ScriptedScorer(ArrayDeque(List(5) { clear }))) { it.setBargeIn(true) }.isNotEmpty())
    }

    @Test
    fun anyFrameSizeFeedsTheSameChunks() {
        val scorer = ScriptedScorer(ArrayDeque(), 0)
        val detector = OpenWakeWordDetector(scorer, meta)
        detector.detect(ShortArray(TEST_FRAME_SAMPLES))
        detector.detect(ShortArray(TEST_FRAME_SAMPLES))
        assertEquals(0L, detector.chunks)
        detector.detect(ShortArray(TEST_FRAME_SAMPLES))
        assertEquals(1L, detector.chunks)
    }

    @Test
    fun severalKeywordsShareTheChunksAndReportWhichOneFired() {
        val stop = meta.copy(phrase = "stop listening", keyword = "stop")
        val scorer = ScriptedScorer(ArrayDeque(List(6) { low }), second = ArrayDeque(listOf(low, low, high, high, low, low)))
        val detector = OpenWakeWordDetector(scorer, listOf(WakeKeyword(meta), WakeKeyword(stop)))
        val fired = List(6) { detector.detect(chunk) }
        assertEquals(listOf(null, null, null, "stop", null, null), fired)
        assertEquals(listOf("ask", "stop"), detector.keywords.map { it.id })
        assertEquals("the chunks were scored once for both", 6L, detector.chunks)
    }

    @Test
    fun theKeywordsMustMatchTheClassifiers() {
        val failure = runCatching { OpenWakeWordDetector(ScriptedScorer(ArrayDeque()), listOf(WakeKeyword(meta), WakeKeyword(meta))) }.exceptionOrNull()
        assertTrue(failure is IllegalArgumentException)
    }

    @Test
    fun theSensitivitySettingChangesTheLiveThresholdWithoutAReset() {
        val between = (meta.thresholds.high + meta.thresholds.medium) / 2
        val scorer = ScriptedScorer(ArrayDeque(List(10) { between }))
        val detector = OpenWakeWordDetector(scorer, meta, Sensitivity.Medium)
        assertNull(detector.detect(chunk))
        detector.sensitivity = Sensitivity.High
        assertEquals("the detector runs on, the next scores use the High threshold", Sensitivity.High, detector.sensitivity)
        assertEquals(0, scorer.resets)
        val fired = List(4) { detector.detect(chunk) }
        assertTrue("High fires on the same score: ${fired}", fired.any { it == KEYWORD_ASK })
    }

    @Test
    fun theLowSettingNeedsAClearerScoreThanHigh() {
        val score = meta.thresholds.medium
        val lowDetector = OpenWakeWordDetector(ScriptedScorer(ArrayDeque(List(6) { score })), meta, Sensitivity.Low)
        assertTrue(List(6) { lowDetector.detect(chunk) }.all { it == null })
        val highDetector = OpenWakeWordDetector(ScriptedScorer(ArrayDeque(List(6) { score })), meta, Sensitivity.High)
        assertTrue(List(6) { highDetector.detect(chunk) }.any { it == KEYWORD_ASK })
    }
}
