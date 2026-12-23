package dev.utubot.phone.net

import okhttp3.HttpUrl
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull

fun enrollLink(text: String): HttpUrl? {
    val url = text.trim().toHttpUrlOrNull() ?: return null
    val segments = url.pathSegments
    if (segments.size < 2 || segments[segments.size - 2] != "enroll" || segments.last().isBlank()) return null
    if (url.scheme != "https") return null
    return url
}

fun serverOf(link: HttpUrl): HttpUrl {
    val prefix = link.pathSegments.dropLast(2).joinToString("") { "$it/" }
    return link.newBuilder().encodedPath("/$prefix").query(null).fragment(null).build()
}

fun hostOf(link: HttpUrl): String = link.host
