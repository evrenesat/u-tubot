package dev.utubot.phone.voice

/** One recording the device reports: its audio session id and its public client audio source. */
data class RecordingInfo(val sessionId: Int, val source: Int)

/** The value of MediaRecorder.AudioSource.HOTWORD, which the public SDK hides, so it is written as a literal. */
const val AUDIO_SOURCE_HOTWORD = 1999

/** Sources whose recordings never count as another app holding the microphone. */
val IGNORED_SOURCES = setOf(AUDIO_SOURCE_HOTWORD)

/**
 * Keeps the recordings that may take the microphone from us. A session id seen for the first time is ignored for its whole
 * life when our own audio is playing at that moment (a barge-in recording of the platform) or its source is in
 * [ignoredSources]. A session id absent from a call is forgotten, so a later recording with the same id is new again.
 */
class RecordingFilter(private val ignoredSources: Set<Int> = IGNORED_SOURCES) {
    private val ignored = mutableMapOf<Int, Boolean>()
    private val sources = mutableMapOf<Int, Int>()

    @Synchronized
    fun counting(recordings: List<RecordingInfo>, playing: Boolean): List<Int> {
        val present = recordings.map { it.sessionId }.toSet()
        ignored.keys.filter { it !in present }.forEach {
            ignored.remove(it)
            sources.remove(it)
        }
        val counting = mutableListOf<Int>()
        for (recording in recordings) {
            sources[recording.sessionId] = recording.source
            val skip = ignored[recording.sessionId] ?: (playing || recording.source in ignoredSources).also {
                ignored[recording.sessionId] = it
            }
            if (!skip) counting += recording.sessionId
        }
        return counting
    }

    /** The last reported source of [sessionId], or null when it is not among the current recordings. */
    @Synchronized
    fun sourceOf(sessionId: Int): Int? = sources[sessionId]
}
