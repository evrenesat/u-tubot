package dev.utubot.phone.voice

import dev.utubot.phone.audio.SAMPLE_RATE
import dev.utubot.phone.audio.wavOf
import java.io.File

const val TRIGGER_CLIP_SECONDS = 3
const val TRIGGER_CLIP_MAX_FILES = 50
private const val CLIP_PREFIX = "trigger-"
private const val CLIP_SUFFIX = ".wav"

/** The last [TRIGGER_CLIP_SECONDS] seconds of audio heard while listening, as a ring of samples. */
class PreTriggerBuffer(seconds: Int = TRIGGER_CLIP_SECONDS) {
    private val ring = ShortArray(seconds * SAMPLE_RATE)
    private var next = 0
    private var size = 0

    fun push(frame: ShortArray, count: Int = frame.size) {
        for (i in 0 until count) {
            ring[next] = frame[i]
            next = (next + 1) % ring.size
        }
        size = minOf(ring.size, size + count)
    }

    /** The buffered audio, oldest first, without its last [dropTailMs] (the wake phrase itself). */
    fun snapshot(dropTailMs: Long = 0): ShortArray {
        val keep = maxOf(0, size - (dropTailMs * SAMPLE_RATE / 1000).toInt())
        val out = ShortArray(keep)
        val start = (next - size + ring.size) % ring.size
        for (i in 0 until keep) out[i] = ring[(start + i) % ring.size]
        return out
    }

    fun clear() {
        next = 0
        size = 0
    }
}

/**
 * Debug builds only: keeps the audio before each wake word trigger as a WAV in app-private storage so false triggers can be
 * listened to (`adb pull`). At most [maxFiles] files stay, oldest removed first. Never uploaded.
 */
class TriggerClipStore(private val dir: File, private val maxFiles: Int = TRIGGER_CLIP_MAX_FILES) {
    fun save(samples: ShortArray, timeMs: Long): File {
        dir.mkdirs()
        val pcm = ByteArray(samples.size * 2)
        for (i in samples.indices) {
            pcm[i * 2] = (samples[i].toInt() and 0xFF).toByte()
            pcm[i * 2 + 1] = (samples[i].toInt() shr 8 and 0xFF).toByte()
        }
        var n = 0
        var file: File
        do {
            file = File(dir, "%s%013d-%02d%s".format(CLIP_PREFIX, timeMs, n++, CLIP_SUFFIX))
        } while (file.exists())
        file.writeBytes(wavOf(pcm))
        prune()
        return file
    }

    fun files(): List<File> =
        dir.listFiles { f -> f.name.startsWith(CLIP_PREFIX) && f.name.endsWith(CLIP_SUFFIX) }
            ?.sortedBy { it.name }.orEmpty()

    private fun prune() {
        val all = files()
        all.take((all.size - maxFiles).coerceAtLeast(0)).forEach { it.delete() }
    }
}
