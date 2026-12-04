package dev.utubot.phone.voice

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

private class FakeRecorder : MicRecorder {
    var released = false
    override fun startRecording() = Unit
    override fun read(samples: ShortArray, offset: Int, size: Int): Int {
        Thread.sleep(1)
        return size
    }
    override fun stop() = Unit
    override fun release() {
        released = true
    }
}

class FrameCaptureTest {
    @Test
    fun pauseReleasesTheMicrophoneAndResumeOpensTheHonouredSource() {
        val opened = mutableListOf<MicSource>()
        val recorders = mutableListOf<FakeRecorder>()
        val capture = FrameCapture(MicSource.Unprocessed, { source ->
            if (source == MicSource.VoiceRecognition) FakeRecorder().also { opened += source; recorders += it } else null
        }, { })
        capture.start({ }, { })
        assertEquals(MicSource.VoiceRecognition, capture.honoured)
        assertTrue(capture.isOpen)
        capture.pause()
        assertFalse(capture.isOpen)
        assertTrue(recorders.single().released)
        capture.resume()
        assertTrue(capture.isOpen)
        assertEquals(listOf(MicSource.VoiceRecognition, MicSource.VoiceRecognition), opened)
        assertEquals(MicSource.VoiceRecognition, capture.honoured)
        capture.stop()
        assertTrue(recorders.last().released)
    }
}

class FrameCaptureGuardTest {
    @Test
    fun aSecondOpenWhileLiveIsRefusedAndNeverOpensASecondRecorder() {
        val recorders = mutableListOf<FakeRecorder>()
        val logs = mutableListOf<String>()
        val capture = FrameCapture(MicSource.VoiceRecognition, { FakeRecorder().also { recorders += it } }, { logs += it })
        capture.start({ }, { })
        val refused = runCatching { capture.start({ }, { }) }
        assertTrue(refused.isFailure)
        assertTrue(logs.any { it == "capture refused: already live" })
        assertEquals(1, recorders.size)
        assertTrue(capture.isOpen)
        capture.stop()
        assertTrue(recorders.single().released)
    }
}
