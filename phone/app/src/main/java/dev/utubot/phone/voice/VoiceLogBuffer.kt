package dev.utubot.phone.voice

import android.util.Log
import dev.utubot.phone.net.ApiException
import java.time.LocalTime
import java.time.format.DateTimeFormatter

/** How many lines of the voice log the phone keeps in memory and sends. */
const val VOICE_LOG_LINES = 400

/**
 * The last [capacity] lines of the voice log, in memory only. Lines are stored as they were logged; a line that is too long
 * for the log is never trimmed here, the caller passes short lines (the voice code logs no tokens, addresses or transcripts).
 */
class VoiceLogBuffer(private val capacity: Int = VOICE_LOG_LINES) {
    private val lines = arrayOfNulls<String>(capacity)
    private var next = 0
    private var count = 0

    @Synchronized
    fun add(line: String) {
        lines[next] = line
        next = (next + 1) % capacity
        if (count < capacity) count++
    }

    /** The lines, oldest first. */
    @Synchronized
    fun snapshot(): List<String> {
        val start = if (count < capacity) 0 else next
        return List(count) { lines[(start + it) % capacity]!! }
    }

    @Synchronized
    fun size(): Int = count

    @Synchronized
    fun clear() {
        lines.fill(null)
        next = 0
        count = 0
    }

    companion object {
        /** The app's own buffer; every voice log line goes through it, see [VoiceLog]. */
        val shared = VoiceLogBuffer()
    }
}

/**
 * What the voice log says about an error: the class and, for a server answer, the HTTP status. Never the message, which can
 * carry an address, a server text or a transcript.
 */
fun errorNote(error: Throwable): String =
    if (error is ApiException) "${error.javaClass.simpleName} status=${error.status ?: "none"}" else error.javaClass.simpleName

private val STAMP: DateTimeFormatter = DateTimeFormatter.ofPattern("HH:mm:ss.SSS")

private fun stamped(line: String): String = "${LocalTime.now().format(STAMP)} $line"

/** Writes to logcat with the voice tag and keeps the same line in the shared buffer; the voice code logs through this only. */
object VoiceLog {
    /** Where a line goes besides the buffer: logcat on the phone; unit tests replace it because android.util.Log is not mocked there. */
    internal var console: (level: Char, message: String, error: Throwable?) -> Unit = { level, message, error ->
        if (level == 'W') Log.w(LOG_TAG, message, error) else Log.i(LOG_TAG, message)
    }

    fun i(message: String) {
        console('I', message, null)
        VoiceLogBuffer.shared.add(stamped("I $message"))
    }

    fun w(message: String) {
        console('W', message, null)
        VoiceLogBuffer.shared.add(stamped("W $message"))
    }

    fun w(message: String, error: Throwable) {
        console('W', message, error)
        VoiceLogBuffer.shared.add(stamped("W $message: ${errorNote(error)}"))
    }

    /** A failed call, logged without its message: [what] says which call, the error says only its class and status. */
    fun failed(what: String, error: Throwable) = w("$what: ${errorNote(error)}")
}
