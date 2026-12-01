package dev.utubot.phone.voice

import android.annotation.SuppressLint
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaRecorder
import dev.utubot.phone.audio.SAMPLE_RATE
import java.io.IOException

const val FRAME_SAMPLES = 512
private const val BYTES_PER_SAMPLE = 2

/** Continuous 16 kHz mono capture in 512-sample frames (what Porcupine expects), as in R2T4's AudioRecorder. */
class FrameCapture {
    @Volatile private var running = false
    private var thread: Thread? = null

    @SuppressLint("MissingPermission")
    fun start(onFrame: (ShortArray) -> Unit, onFailure: (String) -> Unit) {
        val minBuffer = AudioRecord.getMinBufferSize(SAMPLE_RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT)
        if (minBuffer <= 0) throw IOException("No microphone available")
        val record = AudioRecord(
            MediaRecorder.AudioSource.MIC,
            SAMPLE_RATE,
            AudioFormat.CHANNEL_IN_MONO,
            AudioFormat.ENCODING_PCM_16BIT,
            maxOf(minBuffer * 2, SAMPLE_RATE * BYTES_PER_SAMPLE),
        )
        if (record.state != AudioRecord.STATE_INITIALIZED) {
            record.release()
            throw IOException("Could not open the microphone")
        }
        record.startRecording()
        running = true
        thread = Thread({
            val frame = ShortArray(FRAME_SAMPLES)
            try {
                while (running) {
                    var filled = 0
                    while (running && filled < FRAME_SAMPLES) {
                        val read = record.read(frame, filled, FRAME_SAMPLES - filled)
                        if (read < 0) throw IOException("Microphone read failed")
                        filled += read
                    }
                    if (running) onFrame(frame.copyOf())
                }
            } catch (e: Exception) {
                if (running) onFailure(e.message ?: "Microphone stopped")
            } finally {
                runCatching { record.stop() }
                record.release()
            }
        }, "voice-capture").also { it.start() }
    }

    fun stop() {
        running = false
        thread?.join(JOIN_MS)
        thread = null
    }

    private companion object {
        const val JOIN_MS = 1_000L
    }
}
