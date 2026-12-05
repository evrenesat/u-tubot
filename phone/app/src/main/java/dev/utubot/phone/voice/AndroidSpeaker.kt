package dev.utubot.phone.voice

import android.content.Context
import android.os.Bundle
import android.speech.tts.TextToSpeech
import android.speech.tts.UtteranceProgressListener
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.suspendCancellableCoroutine
import java.util.UUID
import java.util.concurrent.atomic.AtomicInteger
import java.util.concurrent.ConcurrentHashMap
import kotlin.coroutines.resume

private val MARKDOWN_NOISE = Regex("[*_`#>|]+")

fun speakable(markdown: String): String = markdown.replace(MARKDOWN_NOISE, " ").replace(Regex("\\s+"), " ").trim()

/** Android's TextToSpeech refuses a text longer than 4000 characters; each chunk stays under this. */
const val SPEECH_CHUNK_MAX_CHARS = 3500
private val SENTENCE_END = Regex("(?<=[.!?])\\s+")

/**
 * The text cut into chunks of at most [max] characters, at sentence ends where possible; a sentence longer than [max]
 * is cut at its last space before the limit. Joined with single spaces, the chunks say the same words as [text].
 */
fun speechChunks(text: String, max: Int = SPEECH_CHUNK_MAX_CHARS): List<String> {
    val chunks = mutableListOf<String>()
    var current = ""
    for (sentence in text.split(SENTENCE_END).filter { it.isNotBlank() }) {
        var rest = sentence.trim()
        while (rest.length > max) {
            val cut = rest.lastIndexOf(' ', max).takeIf { it > 0 } ?: max
            if (current.isNotEmpty()) {
                chunks += current
                current = ""
            }
            chunks += rest.substring(0, cut).trim()
            rest = rest.substring(cut).trim()
        }
        val joined = if (current.isEmpty()) rest else "$current $rest"
        if (joined.length > max) {
            chunks += current
            current = rest
        } else {
            current = joined
        }
    }
    if (current.isNotEmpty()) chunks += current
    return chunks
}

/** Android TextToSpeech (offline engine, no Google speech recognition). */
class AndroidSpeaker(context: Context) : Speaker {
    private val ready = CompletableDeferred<Boolean>()
    @Volatile private var volume = 1f
    private val waiting = ConcurrentHashMap<String, () -> Unit>()
    private val starting = ConcurrentHashMap<String, () -> Unit>()
    private val tts: TextToSpeech = TextToSpeech(context.applicationContext) { status ->
        ready.complete(status == TextToSpeech.SUCCESS)
    }

    init {
        tts.setOnUtteranceProgressListener(object : UtteranceProgressListener() {
            override fun onStart(utteranceId: String?) {
                utteranceId?.let { starting.remove(it) }?.invoke()
            }
            override fun onDone(utteranceId: String?) = finish(utteranceId)
            @Deprecated("Deprecated in Java")
            override fun onError(utteranceId: String?) = finish(utteranceId)
            override fun onStop(utteranceId: String?, interrupted: Boolean) = finish(utteranceId)
        })
    }

    private fun finish(id: String?) {
        id?.let { waiting.remove(it) }?.invoke()
    }

    override suspend fun speak(text: String) = speak(text) { }

    /** [onStart] runs when the first chunk really starts to play; it is not called when nothing plays. */
    override suspend fun speak(text: String, onStart: () -> Unit) {
        if (!ready.await()) return
        val chunks = speechChunks(speakable(text))
        if (chunks.isEmpty()) return
        val ids = chunks.map { UUID.randomUUID().toString() }
        suspendCancellableCoroutine { continuation ->
            val left = AtomicInteger(ids.size)
            ids.forEach { id ->
                waiting[id] = {
                    if (left.decrementAndGet() == 0 && continuation.isActive) continuation.resume(Unit)
                }
            }
            starting[ids.first()] = onStart
            continuation.invokeOnCancellation {
                ids.forEach { waiting.remove(it) }
                starting.remove(ids.first())
                tts.stop()
            }
            val params = Bundle().apply { putFloat(TextToSpeech.Engine.KEY_PARAM_VOLUME, volume) }
            chunks.forEachIndexed { i, chunk ->
                val mode = if (i == 0) TextToSpeech.QUEUE_FLUSH else TextToSpeech.QUEUE_ADD
                if (tts.speak(chunk, mode, params, ids[i]) != TextToSpeech.SUCCESS) finish(ids[i])
            }
        }
    }

    override fun stop() {
        tts.stop()
    }

    override fun setVolume(volume: Float) {
        this.volume = volume.coerceIn(0f, 1f)
    }

    fun shutdown() {
        tts.stop()
        tts.shutdown()
    }
}

/** One process-wide TextToSpeech, shared by the voice loop and the page bridge. */
object TtsHolder {
    @Volatile private var speaker: AndroidSpeaker? = null

    fun get(context: Context): AndroidSpeaker =
        speaker ?: synchronized(this) { speaker ?: AndroidSpeaker(context.applicationContext).also { speaker = it } }
}
