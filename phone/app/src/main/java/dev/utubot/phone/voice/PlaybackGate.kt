package dev.utubot.phone.voice

/** Sources of app audio that play right now (the page's audio, the phone's own TTS); [onChange] fires when the first starts and when the last stops. */
class PlaybackGate(private val onChange: (Boolean) -> Unit) {
    private val active = mutableSetOf<String>()

    @Synchronized
    fun start(source: String) = change { active.add(source) }

    @Synchronized
    fun end(source: String) = change { active.remove(source) }

    /** A new page was loaded: whatever it was playing is gone. */
    @Synchronized
    fun reset() = change { active.clear() }

    @Synchronized
    fun playing(): Boolean = active.isNotEmpty()

    private inline fun change(edit: () -> Unit) {
        val before = active.isNotEmpty()
        edit()
        val after = active.isNotEmpty()
        if (before != after) onChange(after)
    }

    companion object {
        const val PAGE = "page"
        const val TTS = "tts"
    }
}
