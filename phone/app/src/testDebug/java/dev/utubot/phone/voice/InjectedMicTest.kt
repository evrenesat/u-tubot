package dev.utubot.phone.voice

import org.junit.Assert.assertEquals
import org.junit.Test

class InjectedMicTest {
    private fun wav(samples: ShortArray): ByteArray {
        val data = samples.size * 2
        val out = java.nio.ByteBuffer.allocate(44 + data).order(java.nio.ByteOrder.LITTLE_ENDIAN)
        out.put("RIFF".toByteArray()).putInt(36 + data).put("WAVE".toByteArray())
        out.put("fmt ".toByteArray()).putInt(16).putShort(1).putShort(1).putInt(16_000).putInt(32_000).putShort(2).putShort(16)
        out.put("data".toByteArray()).putInt(data)
        samples.forEach { out.putShort(it) }
        return out.array()
    }

    @Test
    fun theSamplesAfterTheDataChunkAreRead() {
        val samples = shortArrayOf(1, -2, 300, -32768, 32767)
        assertEquals(samples.toList(), InjectedMic.readPcm16(wav(samples)).toList())
    }

    @Test
    fun aFileWithoutAWavHeaderIsReadAsRawPcm16() {
        assertEquals(listOf<Short>(256, 2), InjectedMic.readPcm16(byteArrayOf(0, 1, 2, 0)).toList())
    }
}
