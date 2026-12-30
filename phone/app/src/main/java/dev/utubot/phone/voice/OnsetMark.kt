package dev.utubot.phone.voice

/** The oldest onset the server accepts; anything older is ignored, like the page's `ONSET_MAX_MS`. */
const val ONSET_MAX_MS = 600_000L

/** When the user started to talk and what started the turn: [agoMs] is how long ago, in milliseconds. */
data class Onset(val agoMs: Long, val source: String)

/** One turn's onset, marked when the capture starts and taken once when its transcript is emitted. */
class OnsetMark(private val clockMs: () -> Long = { System.nanoTime() / 1_000_000 }) {
    private var atMs: Long? = null
    private var source: String? = null

    fun nowMs(): Long = clockMs()

    @Synchronized
    fun mark(atMs: Long, source: String) {
        this.atMs = atMs
        this.source = source
    }

    /** The onset as milliseconds ago, then cleared; null when nothing was marked, or the age is negative or over [ONSET_MAX_MS]. */
    @Synchronized
    fun take(): Onset? {
        val at = atMs ?: return null
        val src = source ?: return null
        atMs = null
        source = null
        val ago = clockMs() - at
        if (ago < 0 || ago > ONSET_MAX_MS) return null
        return Onset(ago, src)
    }

    @Synchronized
    fun clear() {
        atMs = null
        source = null
    }
}
