package dev.utubot.phone.voice

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json

/** The keyword id of the phrase that starts a prompt; later keywords (start and stop of long listening) get their own ids. */
const val KEYWORD_ASK = "ask"

@Serializable
data class Thresholds(val low: Float, val medium: Float, val high: Float) {
    fun of(sensitivity: Sensitivity): Float = when (sensitivity) {
        Sensitivity.Low -> low
        Sensitivity.Medium -> medium
        Sensitivity.High -> high
    }
}

@Serializable
data class Patience(val window: Int, val required: Int)

@Serializable
data class FeatureModels(val melspectrogram: String, val embedding: String)

/** What `assets/wakeword/<name>.meta.json` says about a wake word model; the thresholds and the patience are never hard-coded. */
@Serializable
data class WakeWordMeta(
    val phrase: String,
    val keyword: String = KEYWORD_ASK,
    val version: String,
    val licence: String,
    val model: String,
    val sha256: String,
    @SerialName("input_shape") val inputShape: List<Int>,
    @SerialName("feature_model_revision") val featureModelRevision: String,
    @SerialName("feature_models") val featureModels: FeatureModels,
    val thresholds: Thresholds,
    val patience: Patience,
    @SerialName("refractory_ms") val refractoryMs: Int,
    @SerialName("licence_source") val licenceSource: String = "",
) {
    companion object {
        private val json = Json { ignoreUnknownKeys = true }
        fun parse(text: String): WakeWordMeta = json.decodeFromString(serializer(), text)
    }
}
