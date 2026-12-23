package dev.utubot.phone.voice

/** How long what the app said can come back through the microphone as a transcript. */
const val ECHO_WINDOW_MS = 30_000L

/** Token overlap (Jaccard) from which a transcript counts as the app's own speech. */
const val ECHO_SIMILARITY = 0.6

/** A transcript shorter than this many words is never taken for an echo (a short real question could match by chance). */
const val ECHO_MIN_TOKENS = 4

/** Spoken texts kept for the comparison. */
private const val ECHO_HISTORY = 8
private val NOT_A_WORD = Regex("[^\\p{L}\\p{N}]+")

/** The set of normalised words of a text: lower case, letters and digits only. */
fun echoTokens(text: String): Set<String> =
    text.lowercase().split(NOT_A_WORD).filter { it.isNotEmpty() }.toSet()

fun echoSimilarity(a: Set<String>, b: Set<String>): Double {
    if (a.isEmpty() || b.isEmpty()) return 0.0
    return a.intersect(b).size.toDouble() / a.union(b).size
}

/** Remembers what the app spoke lately, so a transcript of the app's own voice is dropped instead of becoming a question. */
class SpokenEcho(private val clockMs: () -> Long = System::currentTimeMillis) {
    private val spoken = ArrayDeque<Pair<Long, Set<String>>>()

    @Synchronized
    fun spoke(text: String) {
        val tokens = echoTokens(text)
        if (tokens.isEmpty()) return
        spoken.addLast(clockMs() to tokens)
        while (spoken.size > ECHO_HISTORY) spoken.removeFirst()
    }

    @Synchronized
    fun isEcho(transcript: String): Boolean {
        val now = clockMs()
        while (spoken.isNotEmpty() && now - spoken.first().first > ECHO_WINDOW_MS) spoken.removeFirst()
        val heard = echoTokens(transcript)
        if (heard.size < ECHO_MIN_TOKENS) return false
        return spoken.any { echoSimilarity(heard, it.second) >= ECHO_SIMILARITY }
    }
}
