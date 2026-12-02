package dev.utubot.phone.voice

import android.content.Context
import android.os.Bundle
import android.speech.tts.TextToSpeech
import android.speech.tts.UtteranceProgressListener
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.suspendCancellableCoroutine
import java.util.UUID
import java.util.concurrent.ConcurrentHashMap
import kotlin.coroutines.resume

private val MARKDOWN_NOISE = Regex("[*_`#>|]+")

fun speakable(markdown: String): String = markdown.replace(MARKDOWN_NOISE, " ").replace(Regex("\\s+"), " ").trim()

/** Android TextToSpeech (offline engine, no Google speech recognition). */
class AndroidSpeaker(context: Context) : Speaker {
    private val ready = CompletableDeferred<Boolean>()
    @Volatile private var volume = 1f
    private val waiting = ConcurrentHashMap<String, () -> Unit>()
    private val tts: TextToSpeech = TextToSpeech(context.applicationContext) { status ->
        ready.complete(status == TextToSpeech.SUCCESS)
    }

    init {
        tts.setOnUtteranceProgressListener(object : UtteranceProgressListener() {
            override fun onStart(utteranceId: String?) = Unit
            override fun onDone(utteranceId: String?) = finish(utteranceId)
            @Deprecated("Deprecated in Java")
            override fun onError(utteranceId: String?) = finish(utteranceId)
            override fun onStop(utteranceId: String?, interrupted: Boolean) = finish(utteranceId)
        })
    }

    private fun finish(id: String?) {
        id?.let { waiting.remove(it) }?.invoke()
    }

    override suspend fun speak(text: String) {
        if (!ready.await()) return
        val spoken = speakable(text)
        if (spoken.isEmpty()) return
        suspendCancellableCoroutine { continuation ->
            val id = UUID.randomUUID().toString()
            waiting[id] = { if (continuation.isActive) continuation.resume(Unit) }
            continuation.invokeOnCancellation {
                waiting.remove(id)
                tts.stop()
            }
            val params = Bundle().apply { putFloat(TextToSpeech.Engine.KEY_PARAM_VOLUME, volume) }
            if (tts.speak(spoken, TextToSpeech.QUEUE_FLUSH, params, id) != TextToSpeech.SUCCESS) finish(id)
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
