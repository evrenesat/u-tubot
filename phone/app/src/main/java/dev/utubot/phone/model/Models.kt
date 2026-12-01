package dev.utubot.phone.model

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

@Serializable
data class PairRequest(val code: String, val device: String)

@Serializable
data class PairResponse(val token: String, val user: String? = null)

@Serializable
data class EnrollResponse(val token: String)

@Serializable
data class ScreenState(
    val title: String? = null,
    @SerialName("screen") val kind: String? = null,
    @SerialName("position_s") val positionS: Double? = null,
    @SerialName("duration_s") val durationS: Double? = null,
    @SerialName("paused") val paused: Boolean? = null,
) {
    val playing: Boolean get() = paused == false
}

@Serializable
data class ScreenView(
    val rev: Int = 0,
    val state: ScreenState? = null,
)

@Serializable
data class AskRequest(val question: String)

@Serializable
data class AskCreated(val id: String, val status: String? = null)

@Serializable
data class AskList(val asks: List<Ask> = emptyList())

@Serializable
data class Ask(
    val id: String,
    val question: String = "",
    val status: String = "queued",
    val answer: String? = null,
    val error: String? = null,
    @SerialName("created_at") val createdAt: Double? = null,
    @SerialName("frame_url") val frameUrl: String? = null,
)
