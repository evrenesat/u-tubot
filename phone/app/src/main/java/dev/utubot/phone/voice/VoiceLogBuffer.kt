package dev.utubot.phone.voice

import android.util.Log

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

/** Writes to logcat with the voice tag and keeps the same line in the shared buffer; the voice code logs through this only. */
object VoiceLog {
    fun i(message: String) {
        Log.i(LOG_TAG, message)
        VoiceLogBuffer.shared.add("I $message")
    }

    fun w(message: String) {
        Log.w(LOG_TAG, message)
        VoiceLogBuffer.shared.add("W $message")
    }

    fun w(message: String, error: Throwable) {
        Log.w(LOG_TAG, message, error)
        VoiceLogBuffer.shared.add("W $message: ${error.javaClass.simpleName}")
    }
}
