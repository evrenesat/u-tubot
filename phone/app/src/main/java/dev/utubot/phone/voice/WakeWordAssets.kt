package dev.utubot.phone.voice

import android.content.Context

private const val ASSET_DIR = "wakeword"
const val DEFAULT_WAKE_META = "hey_jarvis.meta.json"
const val SPEECH_MODEL = "silero_vad.onnx"

/** Loads the bundled wake word (the meta file and the models the build fetched into the assets); throws when anything is missing or does not fit. */
fun loadWakeDetector(context: Context, sensitivity: Sensitivity, metaName: String = DEFAULT_WAKE_META): OpenWakeWordDetector {
    fun asset(name: String): ByteArray = context.assets.open("$ASSET_DIR/$name").use { it.readBytes() }
    val meta = WakeWordMeta.parse(String(asset(metaName)))
    return OpenWakeWordDetector.create(
        meta = meta,
        melspectrogram = asset(meta.featureModels.melspectrogram),
        embedding = asset(meta.featureModels.embedding),
        classifier = asset(meta.model),
        sensitivity = sensitivity,
    )
}

/** Loads the Silero VAD model the build fetched; throws when it is missing, and the recorder then falls back to loudness. */
fun loadSpeechDetector(context: Context): SpeechDetector =
    SpeechDetector.create(context.assets.open("$ASSET_DIR/$SPEECH_MODEL").use { it.readBytes() })

/** The phrase of the bundled wake word, or null when its meta file cannot be read. */
fun bundledWakePhrase(context: Context): String? = runCatching {
    WakeWordMeta.parse(context.assets.open("$ASSET_DIR/$DEFAULT_WAKE_META").use { String(it.readBytes()) }).phrase
}.getOrNull()
