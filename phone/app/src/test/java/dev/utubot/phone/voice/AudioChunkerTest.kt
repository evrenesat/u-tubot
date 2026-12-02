package dev.utubot.phone.voice

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/** The size of a capture frame in the loop tests (any size works). */
const val TEST_FRAME_SAMPLES = 512

class AudioChunkerTest {

    @Test
    fun framesOf512BecomeChunksOf1280() {
        val chunker = AudioChunker()
        val chunks = mutableListOf<FloatArray>()
        var next = 0
        repeat(5) {
            chunker.push(ShortArray(TEST_FRAME_SAMPLES) { (next++).toShort() }) { chunk, _ -> chunks += chunk.copyOf() }
        }
        assertEquals("2560 samples in, two chunks out", 2, chunks.size)
        assertEquals("the first chunk has no context", CHUNK_SAMPLES, chunks[0].size)
        assertEquals(0f, chunks[0][0], 0f)
        assertEquals((CHUNK_SAMPLES - 1).toFloat(), chunks[0].last(), 0f)
    }

    @Test
    fun everyLaterChunkStartsWith480SamplesOfTheOnesBefore() {
        val chunker = AudioChunker()
        val chunks = mutableListOf<Pair<FloatArray, Int>>()
        var next = 0
        repeat(10) {
            chunker.push(ShortArray(TEST_FRAME_SAMPLES) { (next++).toShort() }) { chunk, context -> chunks += chunk.copyOf() to context }
        }
        assertEquals(4, chunks.size)
        val (second, context) = chunks[1]
        assertEquals(CONTEXT_SAMPLES, context)
        assertEquals(CONTEXT_SAMPLES + CHUNK_SAMPLES, second.size)
        assertEquals("context starts 480 samples before the chunk", (CHUNK_SAMPLES - CONTEXT_SAMPLES).toFloat(), second[0], 0f)
        assertEquals("the chunk itself follows", CHUNK_SAMPLES.toFloat(), second[CONTEXT_SAMPLES], 0f)
        assertEquals((2 * CHUNK_SAMPLES - 1).toFloat(), second.last(), 0f)
        assertTrue(chunks.drop(1).all { it.second == CONTEXT_SAMPLES })
    }

    @Test
    fun anyFrameSizeGivesTheSameChunks() {
        val audio = ShortArray(CHUNK_SAMPLES * 4 + 7) { (it % 30000).toShort() }
        fun run(size: Int): List<List<Float>> {
            val chunker = AudioChunker()
            val out = mutableListOf<List<Float>>()
            var at = 0
            while (at < audio.size) {
                val n = minOf(size, audio.size - at)
                chunker.push(audio.copyOfRange(at, at + n)) { chunk, _ -> out += chunk.toList() }
                at += n
            }
            return out
        }
        val reference = run(CHUNK_SAMPLES)
        assertEquals(4, reference.size)
        assertEquals(reference, run(TEST_FRAME_SAMPLES))
        assertEquals(reference, run(1))
        assertEquals(reference, run(333))
    }

    @Test
    fun resetForgetsTheContextAndThePartialChunk() {
        val chunker = AudioChunker()
        val seen = mutableListOf<Pair<Int, Int>>()
        chunker.push(ShortArray(CHUNK_SAMPLES + 100)) { chunk, context -> seen += chunk.size to context }
        chunker.reset()
        chunker.push(ShortArray(CHUNK_SAMPLES)) { chunk, context -> seen += chunk.size to context }
        assertEquals(listOf(CHUNK_SAMPLES to 0, CHUNK_SAMPLES to 0), seen)
    }

    @Test
    fun aCountShorterThanTheFrameIsHonoured() {
        val chunker = AudioChunker()
        var chunks = 0
        chunker.push(ShortArray(CHUNK_SAMPLES * 2), count = CHUNK_SAMPLES) { _, _ -> chunks++ }
        assertEquals(1, chunks)
    }
}
