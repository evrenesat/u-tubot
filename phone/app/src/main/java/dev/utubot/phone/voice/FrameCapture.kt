package dev.utubot.phone.voice

import android.annotation.SuppressLint
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaRecorder
import android.media.audiofx.AcousticEchoCanceler
import android.util.Log
import dev.utubot.phone.audio.SAMPLE_RATE
import java.io.IOException

/** The capture reads one wake-word chunk (80 ms) at a time: fewer wake-ups of the CPU than small frames. */
const val CAPTURE_SAMPLES = CHUNK_SAMPLES
private const val BYTES_PER_SAMPLE = 2

/** The recorder's own buffer is this many times the minimum, so a late read does not lose audio. */
const val RECORD_BUFFER_MULTIPLIER = 4

/** A capture that can give the microphone back and take it again. */
interface PausableCapture {
    /** Releases the microphone. Calling it again is a no-op. */
    fun pause()

    /** Opens the microphone again after a [pause]; throws [IOException] while another client still holds it. A no-op when open. */
    fun resume()
}

/**
 * Continuous 16 kHz mono capture in [CAPTURE_SAMPLES]-sample (80 ms) frames from the voice-recognition source.
 * No echo canceller or noise suppressor is attached: they are unreliable on Samsung phones and AOSP discourages them for this
 * source. The voice loop keeps the app's own audio out by gating (it plays, so no prompt is recorded) and by ducking.
 * [pause] releases the microphone (another app, or keyboard dictation, needs it); [resume] opens it again with the same callbacks.
 */
class FrameCapture : PausableCapture {
    private class Session {
        @Volatile var live = true
    }

    @Volatile private var session: Session? = null
    private var thread: Thread? = null
    private var onFrame: ((ShortArray) -> Unit)? = null
    private var onFailure: ((String) -> Unit)? = null

    /** True while the microphone is open. */
    val isOpen: Boolean get() = session?.live == true

    fun start(onFrame: (ShortArray) -> Unit, onFailure: (String) -> Unit) {
        this.onFrame = onFrame
        this.onFailure = onFailure
        open()
    }

    @Synchronized
    override fun pause() {
        halt()
    }

    @Synchronized
    override fun resume() {
        if (isOpen || onFrame == null) return
        open()
    }

    @Synchronized
    fun stop() {
        onFrame = null
        onFailure = null
        halt()
    }

    @SuppressLint("MissingPermission")
    private fun open() {
        val frames = onFrame ?: return
        val failure = onFailure ?: return
        val minBuffer = AudioRecord.getMinBufferSize(SAMPLE_RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT)
        if (minBuffer <= 0) throw IOException("No microphone available")
        val record = AudioRecord(
            MediaRecorder.AudioSource.VOICE_RECOGNITION,
            SAMPLE_RATE,
            AudioFormat.CHANNEL_IN_MONO,
            AudioFormat.ENCODING_PCM_16BIT,
            maxOf(minBuffer * RECORD_BUFFER_MULTIPLIER, CAPTURE_SAMPLES * BYTES_PER_SAMPLE * RECORD_BUFFER_MULTIPLIER),
        )
        if (record.state != AudioRecord.STATE_INITIALIZED) {
            record.release()
            throw IOException("Could not open the microphone")
        }
        if (!echoLogged) {
            echoLogged = true
            Log.i(LOG_TAG, "AcousticEchoCanceler.isAvailable=${AcousticEchoCanceler.isAvailable()} (not attached)")
        }
        try {
            record.startRecording()
        } catch (e: Exception) {
            record.release()
            throw IOException(e.message ?: "Could not start the microphone")
        }
        val mine = Session()
        session = mine
        thread = Thread({
            val frame = ShortArray(CAPTURE_SAMPLES)
            try {
                while (mine.live) {
                    var filled = 0
                    while (mine.live && filled < CAPTURE_SAMPLES) {
                        val read = record.read(frame, filled, CAPTURE_SAMPLES - filled)
                        if (read < 0) throw IOException("Microphone read failed")
                        filled += read
                    }
                    if (mine.live) frames(frame.copyOf())
                }
            } catch (e: Exception) {
                if (mine.live) failure(e.message ?: "Microphone stopped")
            } finally {
                runCatching { record.stop() }
                record.release()
            }
        }, "voice-capture").also { it.start() }
    }

    private fun halt() {
        session?.live = false
        session = null
        thread?.join(JOIN_MS)
        thread = null
    }

    private companion object {
        const val JOIN_MS = 1_000L
        @Volatile var echoLogged = false
    }
}
