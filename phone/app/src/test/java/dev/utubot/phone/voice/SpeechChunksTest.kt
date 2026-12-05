package dev.utubot.phone.voice

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class SpeechChunksTest {
    private fun sentence(i: Int) = "Sentence number $i is about the harbour bridge and the steel arch."

    @Test
    fun aShortTextIsOneChunk() {
        assertEquals(listOf("The bridge opened in 1932."), speechChunks("The bridge opened in 1932."))
    }

    @Test
    fun aLongTextIsCutAtSentenceEndsIntoChunksUnderTheLimit() {
        val text = (1..400).joinToString(" ") { sentence(it) }
        assertTrue(text.length > 4000)
        val chunks = speechChunks(text)
        assertTrue(chunks.size >= 2)
        assertTrue(chunks.all { it.length <= SPEECH_CHUNK_MAX_CHARS })
        assertEquals(text.split(Regex("\\s+")), chunks.joinToString(" ").split(Regex("\\s+")))
        assertTrue(chunks.first().endsWith("."))
    }

    @Test
    fun aSentenceLongerThanTheLimitIsCutAtASpace() {
        val word = "bridge "
        val long = word.repeat(1000).trim()
        val chunks = speechChunks(long, max = 100)
        assertTrue(chunks.all { it.length <= 100 })
        assertEquals(long.split(" "), chunks.joinToString(" ").split(" "))
    }

    @Test
    fun aTextOfFourThousandCharactersOrMoreIsSpokenInPieces() {
        val text = (1..200).joinToString(" ") { sentence(it) }.repeat(2)
        assertTrue(text.length > 4000)
        assertTrue(speechChunks(text).size > 1)
    }

    @Test
    fun emptyTextHasNoChunks() {
        assertTrue(speechChunks("   ").isEmpty())
    }
}
