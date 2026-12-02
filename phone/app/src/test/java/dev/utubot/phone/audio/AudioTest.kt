package dev.utubot.phone.audio

import org.junit.Assert.assertEquals
import org.junit.Test
import java.nio.ByteBuffer
import java.nio.ByteOrder

class AudioTest {
    @Test
    fun wavHeaderDescribes16kMono16Bit() {
        val pcm = ByteArray(100) { it.toByte() }
        val wav = wavOf(pcm)
        val b = ByteBuffer.wrap(wav).order(ByteOrder.LITTLE_ENDIAN)
        assertEquals(144, wav.size)
        assertEquals("RIFF", String(wav, 0, 4))
        assertEquals(136, b.getInt(4))
        assertEquals("WAVE", String(wav, 8, 4))
        assertEquals("fmt ", String(wav, 12, 4))
        assertEquals(1, b.getShort(20).toInt())
        assertEquals(1, b.getShort(22).toInt())
        assertEquals(16_000, b.getInt(24))
        assertEquals(32_000, b.getInt(28))
        assertEquals(2, b.getShort(32).toInt())
        assertEquals(16, b.getShort(34).toInt())
        assertEquals("data", String(wav, 36, 4))
        assertEquals(100, b.getInt(40))
        assertEquals(pcm.toList(), wav.drop(44))
    }
}
