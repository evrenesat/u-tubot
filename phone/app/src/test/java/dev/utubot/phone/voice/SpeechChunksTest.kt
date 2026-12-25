package dev.utubot.phone.voice

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/** The text length Android's text to speech refuses (`TextToSpeech.getMaxSpeechInputLength()`). */
private const val ANDROID_TTS_INPUT_LIMIT = 4000

/** A limit short enough to cut one sentence into several pieces. */
private const val SHORT_LIMIT = 100

private fun sentence(index: Int) = "Sentence number $index is about the harbour bridge and the steel arch."

private fun words(text: String) = text.split(Regex("\\s+"))

class SpeechChunksTest {

    @Test
    fun aShortTextIsOneChunk() {
        assertEquals(listOf("The bridge opened in 1932."), speechChunks("The bridge opened in 1932."))
    }

    @Test
    fun aLongTextIsCutAtSentenceEndsIntoChunksUnderTheLimit() {
        val text = (1..400).joinToString(" ") { sentence(it) }
        assertTrue("the text is longer than the engine takes at once", text.length > ANDROID_TTS_INPUT_LIMIT)
        val chunks = speechChunks(text)
        assertTrue("it is spoken in more than one piece", chunks.size > 1)
        assertTrue("every piece is under the limit", chunks.all { it.length <= SPEECH_CHUNK_MAX_CHARS })
        assertTrue("the first piece ends a sentence", chunks.first().endsWith("."))
        assertEquals("the same words in order", words(text), words(chunks.joinToString(" ")))
    }

    @Test
    fun aSentenceLongerThanTheLimitIsCutAtASpace() {
        val long = "bridge ".repeat(1000).trim()
        val chunks = speechChunks(long, max = SHORT_LIMIT)
        assertTrue("every piece is under the limit", chunks.all { it.length <= SHORT_LIMIT })
        assertEquals("the same words in order", words(long), words(chunks.joinToString(" ")))
    }

    @Test
    fun aSentenceWithNoSpaceIsCutAtTheLimit() {
        val long = "bridge".repeat(40)
        assertTrue("the text has no space and is longer than the limit", ' ' !in long && long.length > SHORT_LIMIT)
        val chunks = speechChunks(long, max = SHORT_LIMIT)
        assertTrue("every piece is under the limit", chunks.all { it.length <= SHORT_LIMIT })
        assertEquals("the pieces are the text cut at the limit", long, chunks.joinToString(""))
    }

    @Test
    fun aTextOfMoreThanFourThousandCharactersIsSpokenInPieces() {
        val text = (1..200).joinToString(" ") { sentence(it) }.repeat(2)
        assertTrue("the text is longer than the engine takes at once", text.length > ANDROID_TTS_INPUT_LIMIT)
        val chunks = speechChunks(text)
        assertTrue("it is spoken in more than one piece", chunks.size > 1)
        assertTrue("every piece is one the engine takes", chunks.all { it.length < ANDROID_TTS_INPUT_LIMIT })
        assertEquals("the same words in order", words(text), words(chunks.joinToString(" ")))
    }

    @Test
    fun blankTextHasNoChunks() {
        assertTrue(speechChunks("").isEmpty())
        assertTrue(speechChunks("   ").isEmpty())
        assertTrue(speechChunks("\n\t ").isEmpty())
    }
}