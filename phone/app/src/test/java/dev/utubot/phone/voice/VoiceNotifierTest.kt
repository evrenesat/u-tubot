package dev.utubot.phone.voice

import org.junit.Assert.assertEquals
import org.junit.Test

class VoiceNotifierTest {
    @Test
    fun aPostAfterShutdownDoesNothing() {
        val posted = mutableListOf<String?>()
        val notifier = VoiceNotifier { posted += it }
        notifier.post("before begin")
        notifier.begin {}
        notifier.post("while running")
        notifier.shutdown {}
        notifier.post("after close")
        notifier.post()
        assertEquals(listOf<String?>("while running"), posted)
    }

    @Test
    fun shutdownRemovesTheForegroundBeforeAnyLaterPost() {
        val events = mutableListOf<String>()
        val notifier = VoiceNotifier { events += "post:${it.orEmpty()}" }
        notifier.begin { events += "start" }
        notifier.shutdown { events += "stop" }
        notifier.post("late")
        assertEquals(listOf("start", "stop"), events)
    }
}
