package dev.utubot.phone.voice

import dev.utubot.phone.model.Ask
import dev.utubot.phone.model.AskCreated
import dev.utubot.phone.model.ScreenView
import dev.utubot.phone.net.PhoneApi
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.IOException

private class LogApi(private val fail: Boolean = false) : PhoneApi {
    val sent = mutableListOf<Pair<String, String>>()
    override suspend fun screen(waitMs: Int?, have: Int?) = ScreenView()
    override suspend fun frame(): ByteArray? = null
    override suspend fun ask(question: String): AskCreated = error("unused")
    override suspend fun asks(): List<Ask> = emptyList()
    override suspend fun frameUrl(path: String): ByteArray? = null
    override suspend fun uploadVoiceLog(text: String, appVersion: String) {
        if (fail) throw IOException("offline")
        sent += text to appVersion
    }
}

class VoiceLogTest {
    @Test
    fun theBufferKeepsTheLastLinesOldestFirst() {
        val buffer = VoiceLogBuffer(capacity = 3)
        assertTrue(buffer.snapshot().isEmpty())
        listOf("a", "b").forEach(buffer::add)
        assertEquals(listOf("a", "b"), buffer.snapshot())
        listOf("c", "d", "e").forEach(buffer::add)
        assertEquals(listOf("c", "d", "e"), buffer.snapshot())
        assertEquals(3, buffer.size())
        buffer.clear()
        assertEquals(0, buffer.size())
        assertTrue(buffer.snapshot().isEmpty())
    }

    @Test
    fun theAppKeepsFourHundredLines() {
        assertEquals(400, VOICE_LOG_LINES)
        val buffer = VoiceLogBuffer()
        repeat(VOICE_LOG_LINES + 25) { buffer.add("line $it") }
        val lines = buffer.snapshot()
        assertEquals(VOICE_LOG_LINES, lines.size)
        assertEquals("line 25", lines.first())
        assertEquals("line ${VOICE_LOG_LINES + 24}", lines.last())
    }

    @Test
    fun theBufferIsSafeAcrossThreads() {
        val buffer = VoiceLogBuffer(capacity = 50)
        val writers = (1..4).map { t -> Thread { repeat(500) { buffer.add("t$t-$it") } } }
        writers.forEach(Thread::start)
        writers.forEach(Thread::join)
        assertEquals(50, buffer.size())
        assertEquals(50, buffer.snapshot().size)
    }

    @Test
    fun theLoggedLinesCarryNoTokensAddressesQuestionsOrTranscripts() {
        val banned = Regex("(?i)(token|bearer|authorization|https?://|question=|transcript|spoken|text=)")
        val voiceSources = java.io.File("src/main/java/dev/utubot/phone/voice").listFiles()!!.filter { it.name.endsWith(".kt") }
        val calls = voiceSources.flatMap { file ->
            file.readLines().filter { it.contains("VoiceLog.i(") || it.contains("VoiceLog.w(") }.map { file.name to it }
        }
        assertTrue("the voice code logs through VoiceLog", calls.size >= 10)
        val leaks = calls.filter { (_, line) -> banned.containsMatchIn(line) }
        assertEquals("voice log lines with a secret-looking word: $leaks", emptyList<Pair<String, String>>(), leaks)
    }

    @Test
    fun aTriggerSendsOnceInTenMinutes() = runBlocking {
        var now = 1_000_000L
        val api = LogApi()
        val buffer = VoiceLogBuffer(capacity = 10).also { it.add("I recording end") }
        val sender = VoiceLogSender(buffer, { api }, { "0.3.80" }, clock = { now })

        assertTrue(sender.sendFor(VoiceLogTrigger.MicOpenFailed))
        now += VOICE_LOG_MIN_INTERVAL_MS - 1
        assertFalse(sender.sendFor(VoiceLogTrigger.SpeechRouteError))
        now += 1
        assertTrue(sender.sendFor(VoiceLogTrigger.TooLittleVoice))
        assertEquals(2, api.sent.size)
        assertEquals("I recording end" to "0.3.80", api.sent.first())
    }

    @Test
    fun aFailedTriggerStillWaitsTheWindowBeforeTheNextTry() = runBlocking {
        var now = 0L
        val down = LogApi(fail = true)
        val sender = VoiceLogSender(VoiceLogBuffer().also { it.add("x") }, { down }, { "1" }, clock = { now })
        var failed = false
        try {
            sender.sendFor(VoiceLogTrigger.HeldQuestion)
        } catch (e: IOException) {
            failed = true
        }
        assertTrue(failed)
        now += 1_000
        assertFalse(sender.sendFor(VoiceLogTrigger.HeldQuestion))
    }

    @Test
    fun aRequestSendsAtOnceAndAnEmptyBufferSendsNothing() = runBlocking {
        val api = LogApi()
        val buffer = VoiceLogBuffer(capacity = 4)
        val sender = VoiceLogSender(buffer, { api }, { "2" }, clock = { 5L })
        sender.sendNow()
        assertTrue("nothing logged yet", api.sent.isEmpty())
        buffer.add("I one")
        buffer.add("W two")
        sender.sendFor(VoiceLogTrigger.SilentMicrophone)
        sender.sendNow()
        assertEquals(2, api.sent.size)
        assertEquals("I one\nW two", api.sent.first().first)
    }
}
