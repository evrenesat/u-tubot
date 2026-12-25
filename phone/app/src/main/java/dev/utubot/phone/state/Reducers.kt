package dev.utubot.phone.state

fun backoffMs(failures: Int): Long {
    if (failures <= 0) return 0L
    val exp = (failures - 1).coerceAtMost(5)
    return (1000L shl exp).coerceAtMost(30_000L)
}

fun errorLine(error: Throwable): String =
    (error.message ?: "Something went wrong").lineSequence().first().take(200)