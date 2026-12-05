package dev.utubot.phone.voice

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

class InjectedMicTest {
    @get:Rule val folder = TemporaryFolder()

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

    @Test
    fun theSourceDeliversNoiseUntilPlayThenTheFileFromItsFirstFrameInRealTime() {
        val frame = 1280
        val fileSamples = ShortArray(frame * 2) { 1000 }
        val file = folder.newFile("current.wav").apply { writeBytes(wav(fileSamples)) }
        val mic = InjectedMic(file)
        mic.startRecording()

        val before = ShortArray(frame)
        assertEquals(frame, mic.read(before, 0, frame))
        assertTrue("noise before PLAY", before.none { it == 1000.toShort() })
        assertTrue("noise is quiet", before.all { kotlin.math.abs(it.toInt()) < 200 })

        assertTrue(InjectedMic.playRunning())
        val started = System.currentTimeMillis()
        val first = ShortArray(frame)
        assertEquals(frame, mic.read(first, 0, frame))
        val second = ShortArray(frame)
        assertEquals(frame, mic.read(second, 0, frame))
        val third = ShortArray(frame)
        assertEquals(frame, mic.read(third, 0, frame))
        val elapsed = System.currentTimeMillis() - started

        assertEquals(fileSamples.take(frame), first.toList())
        assertEquals(fileSamples.take(frame), second.toList())
        assertTrue("noise after the file", third.all { kotlin.math.abs(it.toInt()) < 200 })
        assertTrue("paced in real time, took $elapsed ms", elapsed >= 2 * 80 - 10)
        mic.release()
    }

    @Test
    fun playWithNoRunningRecordingReportsSo() {
        mic(folder.newFile("none.wav").apply { writeBytes(wav(ShortArray(4))) }).release()
        assertEquals(false, InjectedMic.playRunning())
    }

    private fun mic(file: java.io.File): InjectedMic = InjectedMic(file).also { it.startRecording() }
}
