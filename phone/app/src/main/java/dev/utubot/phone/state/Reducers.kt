package dev.utubot.phone.state

import dev.utubot.phone.model.Ask

fun mergeAsks(current: List<Ask>, fresh: List<Ask>): List<Ask> {
    val byId = LinkedHashMap<String, Ask>()
    fresh.forEach { byId[it.id] = it }
    current.forEach { byId.putIfAbsent(it.id, it) }
    return byId.values.toList()
}

fun isOpen(ask: Ask): Boolean = ask.status == "queued" || ask.status == "working"

fun hasOpenAsk(asks: List<Ask>): Boolean = asks.any(::isOpen)

fun backoffMs(failures: Int): Long {
    if (failures <= 0) return 0L
    val exp = (failures - 1).coerceAtMost(5)
    return (1000L shl exp).coerceAtMost(30_000L)
}

fun shouldRefreshFrame(changed: Boolean, playing: Boolean, sinceLastMs: Long): Boolean =
    if (playing) sinceLastMs >= 5_000L else changed

fun errorLine(error: Throwable): String =
    (error.message ?: "Something went wrong").lineSequence().first().take(200)
