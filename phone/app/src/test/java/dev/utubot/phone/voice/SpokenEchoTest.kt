package dev.utubot.phone.voice

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class SpokenEchoTest {
    @Test
    fun tokensIgnoreCasePunctuationAndOrder() {
        assertEquals(setOf("hello", "world", "42"), echoTokens("Hello, WORLD! 42."))
    }

    @Test
    fun similarityIsTheJaccardOverlap() {
        assertEquals(1.0, echoSimilarity(echoTokens("a b c"), echoTokens("c b a")), 0.0)
        assertEquals(0.5, echoSimilarity(echoTokens("a b"), echoTokens("a c b d")), 0.0)
        assertEquals(0.0, echoSimilarity(emptySet(), echoTokens("a")), 0.0)
    }

    @Test
    fun aSlightlyMisheardCopyIsAnEchoAndAnUnrelatedQuestionIsNot() {
        var now = 0L
        val echo = SpokenEcho { now }
        echo.spoke("The film starts in nineteen fifty with a storm over the harbour.")
        assertTrue(echo.isEcho("the film starts in nineteen fifty with a storm over the harbor"))
        assertFalse(echo.isEcho("what is the weather like tomorrow"))
        assertFalse(echo.isEcho("film"))
        assertFalse(echo.isEcho(""))
    }

    @Test
    fun whatWasSaidLongAgoIsForgotten() {
        var now = 0L
        val echo = SpokenEcho { now }
        echo.spoke("one two three four")
        now = ECHO_WINDOW_MS
        assertTrue(echo.isEcho("one two three four"))
        now = ECHO_WINDOW_MS + 1
        assertFalse(echo.isEcho("one two three four"))
    }

    @Test
    fun onlyTheLatestTextsAreKept() {
        var now = 0L
        val echo = SpokenEcho { now }
        echo.spoke("alpha beta gamma delta")
        repeat(10) { echo.spoke("filler number $it here today") }
        assertFalse(echo.isEcho("alpha beta gamma delta"))
    }
}
