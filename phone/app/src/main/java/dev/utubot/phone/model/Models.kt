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
    val kind: String? = null,
    @SerialName("position_s") val positionS: Double? = null,
    @SerialName("duration_s") val durationS: Double? = null,
    val playing: Boolean = false,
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
    @SerialName("created_at") val createdAt: String? = null,
    val frame: Boolean = false,
)
