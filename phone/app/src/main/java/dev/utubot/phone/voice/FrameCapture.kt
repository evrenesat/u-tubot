package dev.utubot.phone.voice

import android.annotation.SuppressLint
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaRecorder
import android.media.audiofx.AcousticEchoCanceler
import android.media.audiofx.AudioEffect
import android.media.audiofx.NoiseSuppressor
import dev.utubot.phone.audio.SAMPLE_RATE
import java.io.IOException

const val FRAME_SAMPLES = 512
private const val BYTES_PER_SAMPLE = 2

/**
 * Continuous 16 kHz mono capture in 512-sample frames (what Porcupine expects), as in R2T4's AudioRecorder.
 * It records from the voice-recognition source and adds echo cancelling and noise suppression where the phone has them,
 * as a second guard: the voice loop itself ignores frames while the app plays audio.
 */
class FrameCapture {
    @Volatile private var running = false
    private var thread: Thread? = null

    @SuppressLint("MissingPermission")
    fun start(onFrame: (ShortArray) -> Unit, onFailure: (String) -> Unit) {
        val minBuffer = AudioRecord.getMinBufferSize(SAMPLE_RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT)
        if (minBuffer <= 0) throw IOException("No microphone available")
        val record = AudioRecord(
            MediaRecorder.AudioSource.VOICE_RECOGNITION,
            SAMPLE_RATE,
            AudioFormat.CHANNEL_IN_MONO,
            AudioFormat.ENCODING_PCM_16BIT,
            maxOf(minBuffer * 2, SAMPLE_RATE * BYTES_PER_SAMPLE),
        )
        if (record.state != AudioRecord.STATE_INITIALIZED) {
            record.release()
            throw IOException("Could not open the microphone")
        }
        val effects = mutableListOf<AudioEffect>()
        try {
            if (AcousticEchoCanceler.isAvailable()) AcousticEchoCanceler.create(record.audioSessionId)?.let { effects += it }
            if (NoiseSuppressor.isAvailable()) NoiseSuppressor.create(record.audioSessionId)?.let { effects += it }
            effects.forEach { runCatching { it.enabled = true } }
            record.startRecording()
        } catch (e: Exception) {
            effects.forEach { runCatching { it.release() } }
            record.release()
            throw IOException(e.message ?: "Could not start the microphone")
        }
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
                effects.forEach { runCatching { it.release() } }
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
