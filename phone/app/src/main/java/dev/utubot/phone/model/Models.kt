package dev.utubot.phone.model

import kotlinx.serialization.Serializable

@Serializable
data class PairRequest(val code: String, val device: String)

@Serializable
data class PairResponse(val token: String, val user: String? = null)

@Serializable
data class EnrollResponse(val token: String)