package dev.utubot.phone.voice

/**
 * Every voice notification goes through [post]; [begin] and [shutdown] flip the foreground flag under the same lock,
 * so a post that races a shutdown either lands before the notification is removed or does nothing at all.
 */
class VoiceNotifier(private val post: (String?) -> Unit) {
    private val lock = Any()
    private var foreground = false

    fun begin(startForeground: () -> Unit) = synchronized(lock) {
        startForeground()
        foreground = true
    }

    fun shutdown(stopForeground: () -> Unit) = synchronized(lock) {
        foreground = false
        stopForeground()
    }

    fun post(message: String? = null) = synchronized(lock) {
        if (foreground) post.invoke(message)
    }
}
