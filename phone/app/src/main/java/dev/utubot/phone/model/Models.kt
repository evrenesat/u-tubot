package dev.utubot.phone.model

import kotlinx.serialization.Serializable

@Serializable
data class PairRequest(val code: String, val device: String)

@Serializable
data class PairResponse(val token: String, val user: String? = null)

@Serializable
data class EnrollResponse(val token: String)

/** One hit of `GET /v1/settings/index`: the setting key, its fields, the best matched field and its snippet. */
@Serializable
data class SettingsHit(
    val key: String,
    val title: String = "",
    val path: String = "",
    val help: String = "",
    val rank: String = "",
    val snippet: String = "",
)

@Serializable
data class SettingsIndexResponse(val results: List<SettingsHit> = emptyList())