package dev.utubot.phone.voice

import android.annotation.SuppressLint
import android.content.Context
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

/** A capture that can give the microphone back and take it again. */
interface PausableCapture {
    /** Releases the microphone. Calling it again is a no-op. */
    fun pause()

    /** Opens the microphone again after a [pause]; throws [IOException] while another client still holds it. A no-op when open. */
    fun resume()
}

/**
 * The source that opens: [requested] when the device gives it, else [MicSource.VoiceRecognition]. Throws when the
 * fallback fails too (or when VoiceRecognition itself was requested and refused).
 */
fun honouredSource(requested: MicSource, opens: (MicSource) -> Boolean): MicSource {
    if (opens(requested)) return requested
    if (requested == MicSource.VoiceRecognition || !opens(MicSource.VoiceRecognition)) throw IOException("Could not open the microphone")
    return MicSource.VoiceRecognition
}

/** The part of an open microphone that the capture uses: a fake stands in for it in unit tests. */
interface MicRecorder {
    fun startRecording()
    fun read(samples: ShortArray, offset: Int, size: Int): Int
    fun stop()
    fun release()

    /** The audio session id of this recorder: a recording with this id is ours and never counts as another app's. */
    fun audioSessionId(): Int = 0
}

/** Opens [source] or returns null when the device refuses it. */
typealias MicOpener = (MicSource) -> MicRecorder?

/**
 * The microphone opener of the app. [MicSource.Injected] is the debug WAV reader, found by name: a release build does not contain
 * it, so the source opens nothing there (and [MicSource.fromParam] never selects it).
 */
fun deviceMicOpener(context: Context): MicOpener = { source ->
    if (source == MicSource.Injected) injectedRecorder(context) else androidRecorder(source)
}

private fun injectedRecorder(context: Context): MicRecorder? = runCatching {
    Class.forName(INJECTED_MIC_CLASS).getMethod("open", Context::class.java).invoke(null, context) as? MicRecorder
}.getOrNull()

private const val INJECTED_MIC_CLASS = "dev.utubot.phone.voice.InjectedMic"

/**
 * Continuous 16 kHz mono capture in [CAPTURE_SAMPLES]-sample (80 ms) frames from the requested source.
 * No echo canceller or noise suppressor is attached: they are unreliable on Samsung phones and AOSP discourages them for this
 * source. The voice loop keeps the app's own audio out by gating (it plays, so no prompt is recorded) and by ducking.
 * A source the device refuses falls back to [MicSource.VoiceRecognition]; [honoured] is the source that really opened.
 * [pause] releases the microphone (another app, or keyboard dictation, needs it); [resume] opens it again with the same callbacks.
 */
class FrameCapture(
    val requested: MicSource = MicSource.VoiceRecognition,
    private val opener: MicOpener = ::androidRecorder,
    private val log: (String) -> Unit = { Log.i(LOG_TAG, it) },
) : PausableCapture {
    private class Session(val number: Int) {
        @Volatile var live = true
    }

    @Volatile private var session: Session? = null
    private var thread: Thread? = null
    private var onFrame: ((ShortArray) -> Unit)? = null
    private var onFailure: ((String) -> Unit)? = null

    /** The source the microphone opened: [requested], or VoiceRecognition after a fallback. */
    @Volatile var honoured: MicSource = requested
        private set

    /** True while the microphone is open. */
    val isOpen: Boolean get() = session?.live == true

    @Volatile private var owned: Set<Int> = emptySet()

    /** The audio session ids this capture has opened the microphone with; read without the lock (the main thread asks). */
    fun ownSessionIds(): Set<Int> = owned

    private fun own(id: Int) {
        owned = (owned + id).toList().takeLast(OWN_SESSIONS_KEPT).toSet()
    }

    /** Opens the microphone. A second open while any capture in the process is live is refused and logged: never a second reader, never a second AudioRecord. */
    @Synchronized
    fun start(onFrame: (ShortArray) -> Unit, onFailure: (String) -> Unit) {
        this.onFrame = onFrame
        this.onFailure = onFailure
        open()
    }

    @Synchronized
    override fun pause() {
        halt("pause")
    }

    @Synchronized
    override fun resume() {
        if (isOpen || onFrame == null) return
        open()
    }

    @Synchronized
    fun stop(reason: String = "stop") {
        onFrame = null
        onFailure = null
        halt(reason)
    }

    private fun open() {
        val frames = onFrame ?: return
        val failure = onFailure ?: return
        if (!live.compareAndSet(0, 1)) {
            log("capture refused: already live")
            throw IOException("capture refused: already live")
        }
        val opened: MicRecorder
        try {
            var record: MicRecorder? = null
            honoured = honouredSource(requested) { source -> opener(source)?.also { record = it } != null }
            if (honoured != requested) log("Microphone source ${requested.name} is not available, using ${honoured.name}")
            opened = record ?: throw IOException("Could not open the microphone")
            log("Microphone source ${honoured.name} (${honoured.label}), $SAMPLE_RATE Hz, PCM16 mono")
            try {
                opened.startRecording()
            } catch (e: Exception) {
                opened.release()
                throw IOException(e.message ?: "Could not start the microphone")
            }
        } catch (e: Exception) {
            live.decrementAndGet()
            throw e
        }
        val mine = Session(started.incrementAndGet())
        own(opened.audioSessionId())
        session = mine
        log("capture#${mine.number} start ${honoured.name}")
        thread = Thread({
            val frame = ShortArray(CAPTURE_SAMPLES)
            try {
                while (mine.live) {
                    var filled = 0
                    while (mine.live && filled < CAPTURE_SAMPLES) {
                        val read = opened.read(frame, filled, CAPTURE_SAMPLES - filled)
                        if (read < 0) throw IOException("Microphone read failed")
                        filled += read
                    }
                    if (mine.live) frames(frame.copyOf())
                }
            } catch (e: Exception) {
                if (mine.live) failure(e.message ?: "Microphone stopped")
            } finally {
                runCatching { opened.stop() }
                opened.release()
                live.decrementAndGet()
            }
        }, "voice-capture").also { it.start() }
    }

    private fun halt(reason: String) {
        session?.let {
            it.live = false
            log("capture#${it.number} stop $reason")
        }
        session = null
        thread?.join(JOIN_MS)
        thread = null
    }

    companion object {
        private const val JOIN_MS = 1_000L
        private const val OWN_SESSIONS_KEPT = 8
        private val started = java.util.concurrent.atomic.AtomicInteger()
        private val live = java.util.concurrent.atomic.AtomicInteger()

        /** Microphone captures open in this process right now; more than one is a bug (two readers steal each other's audio). */
        fun liveCount(): Int = live.get()
    }
}

private var echoLogged = false

@SuppressLint("MissingPermission")
internal fun androidRecorder(source: MicSource): MicRecorder? {
    val minBuffer = AudioRecord.getMinBufferSize(SAMPLE_RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT)
    if (minBuffer <= 0) return null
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
    if (!echoLogged) {
        echoLogged = true
        Log.i(LOG_TAG, "AcousticEchoCanceler.isAvailable=${AcousticEchoCanceler.isAvailable()} (not attached)")
    }
    return object : MicRecorder {
        override fun startRecording() = record.startRecording()
        override fun read(samples: ShortArray, offset: Int, size: Int): Int = record.read(samples, offset, size)
        override fun stop() = record.stop()
        override fun release() = record.release()
        override fun audioSessionId(): Int = record.audioSessionId
    }
}
