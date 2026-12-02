package dev.utubot.phone.voice

import android.annotation.SuppressLint
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.audiofx.AcousticEchoCanceler
import android.util.Log
import dev.utubot.phone.audio.SAMPLE_RATE
import java.io.IOException

/** The capture reads one wake-word chunk (80 ms) at a time: fewer wake-ups of the CPU than small frames. */
const val CAPTURE_SAMPLES = CHUNK_SAMPLES
private const val BYTES_PER_SAMPLE = 2

/** The recorder's own buffer is this many times the minimum, so a late read does not lose audio. */
const val RECORD_BUFFER_MULTIPLIER = 4

/**
 * The source that opens: [requested] when the device gives it, else [MicSource.VoiceRecognition]. Throws when the
 * fallback fails too (or when VoiceRecognition itself was requested and refused).
 */
fun honouredSource(requested: MicSource, opens: (MicSource) -> Boolean): MicSource {
    if (opens(requested)) return requested
    if (requested == MicSource.VoiceRecognition || !opens(MicSource.VoiceRecognition)) throw IOException("Could not open the microphone")
    return MicSource.VoiceRecognition
}

/**
 * Continuous 16 kHz mono capture in [CAPTURE_SAMPLES]-sample (80 ms) frames from the requested source.
 * No echo canceller or noise suppressor is attached: they are unreliable on Samsung phones and AOSP discourages them for this
 * source. The voice loop keeps the app's own audio out by gating (it plays, so no prompt is recorded) and by ducking.
 * A source the device refuses falls back to [MicSource.VoiceRecognition]; [honoured] is the source that really opened.
 */
class FrameCapture(val requested: MicSource = MicSource.VoiceRecognition) {
    @Volatile private var running = false
    private var thread: Thread? = null

    /** The source the microphone opened: [requested], or VoiceRecognition after a fallback. */
    @Volatile var honoured: MicSource = requested
        private set

    @SuppressLint("MissingPermission")
    fun start(onFrame: (ShortArray) -> Unit, onFailure: (String) -> Unit) {
        val minBuffer = AudioRecord.getMinBufferSize(SAMPLE_RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT)
        if (minBuffer <= 0) throw IOException("No microphone available")
        var record: AudioRecord? = null
        honoured = honouredSource(requested) { source -> open(source, minBuffer)?.also { record = it } != null }
        if (honoured != requested) Log.w(LOG_TAG, "Microphone source ${requested.name} is not available, using ${honoured.name}")
        val opened = record ?: throw IOException("Could not open the microphone")
        Log.i(LOG_TAG, "Microphone source ${honoured.name} (${honoured.label}), $SAMPLE_RATE Hz, PCM16 mono")
        if (!echoLogged) {
            echoLogged = true
            Log.i(LOG_TAG, "AcousticEchoCanceler.isAvailable=${AcousticEchoCanceler.isAvailable()} (not attached)")
        }
        try {
            opened.startRecording()
        } catch (e: Exception) {
            opened.release()
            throw IOException(e.message ?: "Could not start the microphone")
        }
        running = true
        thread = Thread({
            val frame = ShortArray(CAPTURE_SAMPLES)
            try {
                while (running) {
                    var filled = 0
                    while (running && filled < CAPTURE_SAMPLES) {
                        val read = opened.read(frame, filled, CAPTURE_SAMPLES - filled)
                        if (read < 0) throw IOException("Microphone read failed")
                        filled += read
                    }
                    if (running) onFrame(frame.copyOf())
                }
            } catch (e: Exception) {
                if (running) onFailure(e.message ?: "Microphone stopped")
            } finally {
                runCatching { opened.stop() }
                opened.release()
            }
        }, "voice-capture").also { it.start() }
    }

    private fun open(source: MicSource, minBuffer: Int): AudioRecord? {
        val record = runCatching {
            AudioRecord(
                source.audioSource,
                SAMPLE_RATE,
                AudioFormat.CHANNEL_IN_MONO,
                AudioFormat.ENCODING_PCM_16BIT,
                maxOf(minBuffer * RECORD_BUFFER_MULTIPLIER, CAPTURE_SAMPLES * BYTES_PER_SAMPLE * RECORD_BUFFER_MULTIPLIER),
            )
        }.getOrNull() ?: return null
        if (record.state != AudioRecord.STATE_INITIALIZED) {
            record.release()
            return null
        }
        return record
    }

    fun stop() {
        running = false
        thread?.join(JOIN_MS)
        thread = null
    }

    private companion object {
        const val JOIN_MS = 1_000L
        @Volatile var echoLogged = false
    }
}
