package dev.utubot.phone.voice

import android.content.Context
import android.util.Log
import java.io.File
import java.io.IOException
import java.util.Random

/**
 * Debug builds only: a [MicRecorder] that delivers room-level noise (rms [NOISE_RMS]) until [play] is called (the debug
 * broadcast `PLAY_INJECTED`), then reads 16 kHz mono PCM16 from a WAV file from its first frame, in real time, 80 ms frames
 * 80 ms apart; after the file, noise again. Found by reflection from the app's microphone opener; release builds do not have
 * this class.
 */
class InjectedMic(private val file: File) : MicRecorder {
    private var pcm: ShortArray = ShortArray(0)
    private var position = 0
    private var filePosition = 0
    private var playing = false
    private var startedAt = 0L
    @Volatile private var stopped = false
    @Volatile private var playRequested = false
    private val noise = Random(NOISE_SEED)

    override fun startRecording() {
        pcm = readPcm16(file.readBytes())
        position = 0
        filePosition = 0
        playing = false
        startedAt = System.currentTimeMillis()
        stopped = false
        playRequested = false
        current = this
    }

    /** Starts the file from its first frame at the next 80 ms frame boundary (the debug PLAY_INJECTED broadcast). */
    fun play() {
        playRequested = true
    }

    override fun read(samples: ShortArray, offset: Int, size: Int): Int {
        if (stopped) return -1
        val inFrame = position % CHUNK_SAMPLES
        if (inFrame == 0) {
            val due = startedAt + position * MS_PER_SECOND / SAMPLE_RATE
            val wait = due - System.currentTimeMillis()
            if (wait > 0) Thread.sleep(wait)
            if (playRequested) {
                playRequested = false
                playing = true
                filePosition = 0
            }
        }
        val n = minOf(size, CHUNK_SAMPLES - inFrame)
        for (i in 0 until n) {
            samples[offset + i] = if (playing && filePosition < pcm.size) pcm[filePosition++] else noiseSample()
            position++
        }
        return n
    }

    private fun noiseSample(): Short = (noise.nextGaussian() * NOISE_RMS).toInt().coerceIn(-Short.MAX_VALUE.toInt(), Short.MAX_VALUE.toInt()).toShort()

    override fun stop() {
        stopped = true
        if (current === this) current = null
    }

    override fun release() {
        stopped = true
        if (current === this) current = null
    }

    companion object {
        @Volatile private var current: InjectedMic? = null

        const val NOISE_RMS = 8.0
        private const val NOISE_SEED = 7L
        private const val SAMPLE_RATE = 16_000
        private const val CHUNK_SAMPLES = 1280
        private const val MS_PER_SECOND = 1000L
        private const val RIFF_HEADER = 44

        /** The file the injected source reads: the app's external files dir (adb-pushable) first, then the app-private one. */
        fun fileFor(context: Context): File? {
            val external = File(context.getExternalFilesDir(null), "inject/current.wav")
            if (external.isFile) return external
            val private = File(context.filesDir, "inject/current.wav")
            return if (private.isFile) private else null
        }

        /** Asks the running injected recording to start its file now; false when no injected recording is running. */
        fun playRunning(): Boolean {
            val mic = current ?: return false
            mic.play()
            return true
        }

        @JvmStatic
        fun open(context: Context): MicRecorder? {
            val file = fileFor(context) ?: run {
                Log.w(LOG_TAG, "injected microphone: no file at inject/current.wav")
                return null
            }
            return InjectedMic(file)
        }

        /** The PCM16 samples after the "data" chunk of a WAV file; a file with no WAV header is read as raw PCM16. */
        fun readPcm16(bytes: ByteArray): ShortArray {
            val start = dataOffset(bytes)
            if (start < 0) throw IOException("not a WAV file")
            val count = (bytes.size - start) / 2
            return ShortArray(count) { i ->
                val lo = bytes[start + 2 * i].toInt() and 0xff
                val hi = bytes[start + 2 * i + 1].toInt()
                ((hi shl 8) or lo).toShort()
            }
        }

        private fun dataOffset(bytes: ByteArray): Int {
            if (bytes.size < RIFF_HEADER || String(bytes, 0, 4, Charsets.US_ASCII) != "RIFF") return 0
            var at = 12
            while (at + 8 <= bytes.size) {
                val id = String(bytes, at, 4, Charsets.US_ASCII)
                val size = (bytes[at + 4].toInt() and 0xff) or ((bytes[at + 5].toInt() and 0xff) shl 8) or
                    ((bytes[at + 6].toInt() and 0xff) shl 16) or ((bytes[at + 7].toInt() and 0xff) shl 24)
                if (id == "data") return at + 8
                at += 8 + size + (size and 1)
            }
            return -1
        }
    }
}
