package dev.utubot.phone.voice

import org.junit.Assert.assertTrue
import org.junit.Test
import java.lang.management.ManagementFactory

/** The always-on path (capture frame to detector decision) must not allocate per chunk beyond what ONNX Runtime itself needs. */
class HotPathAllocationTest {
    /** Before the change this was 31,677 bytes per chunk; now about 4,700 (what ONNX Runtime returns for its three runs). */
    private val budgetBytesPerChunk = 8_000L

    @Test
    fun steadyStateChunksStayUnderTheAllocationBudget() {
        val bean = ManagementFactory.getThreadMXBean() as com.sun.management.ThreadMXBean
        val detector = WakeWordFixtures.detector()
        try {
            val audio = WakeWordFixtures.paddedSamples("hey_jarvis.wav")
            val frame = ShortArray(CAPTURE_SAMPLES)
            fun feed(chunks: Int) {
                repeat(chunks) { i -> System.arraycopy(audio, (i * CAPTURE_SAMPLES) % (audio.size - CAPTURE_SAMPLES), frame, 0, CAPTURE_SAMPLES); detector.detect(frame) }
            }
            feed(60)
            val id = Thread.currentThread().id
            val before = bean.getThreadAllocatedBytes(id)
            val chunks = 100
            feed(chunks)
            val perChunk = (bean.getThreadAllocatedBytes(id) - before) / chunks
            println("ALLOC bytes per chunk: $perChunk")
            assertTrue("allocated $perChunk bytes per chunk, budget $budgetBytesPerChunk", perChunk <= budgetBytesPerChunk)
        } finally {
            detector.close()
        }
    }
}
