package dev.utubot.phone.voice

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File

class TriggerClipsTest {
    @get:Rule val tmp = TemporaryFolder()

    @Test
    fun theBufferKeepsTheLastThreeSecondsInOrder() {
        val buffer = PreTriggerBuffer(seconds = 1)
        var n = 0
        repeat(40) { buffer.push(ShortArray(TEST_FRAME_SAMPLES) { (n++ % 30000).toShort() }) }
        val clip = buffer.snapshot()
        assertEquals(16_000, clip.size)
        assertEquals(((40 * TEST_FRAME_SAMPLES - 16_000) % 30000).toShort(), clip.first())
        assertEquals(((40 * TEST_FRAME_SAMPLES - 1) % 30000).toShort(), clip.last())
    }

    @Test
    fun aShortHistoryGivesAShortClipAndClearEmptiesIt() {
        val buffer = PreTriggerBuffer()
        buffer.push(ShortArray(100) { 5 })
        assertEquals(100, buffer.snapshot().size)
        buffer.clear()
        assertEquals(0, buffer.snapshot().size)
    }

    @Test
    fun clipsAreWavFilesAndAtMostFiftyStay() {
        val store = TriggerClipStore(File(tmp.root, "clips"))
        repeat(TRIGGER_CLIP_MAX_FILES + 7) { store.save(ShortArray(160) { 1 }, 1_000L + it) }
        store.save(ShortArray(160), 1_000L + 3)
        val files = store.files()
        assertEquals(TRIGGER_CLIP_MAX_FILES, files.size)
        assertTrue("the oldest were removed", files.none { it.name.contains("0000000001000-") })
        val wav = files.last().readBytes()
        assertEquals("RIFF", String(wav, 0, 4))
        assertEquals(44 + 320, wav.size)
    }

    @Test
    fun twoClipsInTheSameMillisecondBothStay() {
        val store = TriggerClipStore(File(tmp.root, "same"))
        store.save(ShortArray(8), 5)
        store.save(ShortArray(8), 5)
        assertEquals(2, store.files().size)
    }
}
