package dev.utubot.phone.voice

import dev.utubot.phone.model.Ask
import dev.utubot.phone.net.ApiException
import dev.utubot.phone.net.UtubotApi
import dev.utubot.phone.model.AskCreated
import dev.utubot.phone.model.ScreenView
import dev.utubot.phone.net.PhoneApi
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import java.io.IOException
import java.net.ServerSocket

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
    @Before
    fun fresh() {
        VoiceLogWindow.forgetForTests()
        VoiceLogBuffer.shared.clear()
        VoiceLog.console = { _, _, _ -> }
    }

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
        val banned = Regex("(?i)(token|bearer|authorization|https?://|question=|transcript|spoken|text=|\\\$\\{?[a-zA-Z]*\\.message|\\bmessage\\b)")
        val voiceSources = java.io.File("src/main/java/dev/utubot/phone/voice").listFiles()!!.filter { it.name.endsWith(".kt") }
        val calls = voiceSources.flatMap { file ->
            file.readLines().filter { Regex("VoiceLog\\.[iw]\\(|(^|\\s)log\\(|\\bfailed\\(").containsMatchIn(it) }.map { file.name to it }
        }
        assertTrue("the voice code logs through VoiceLog", calls.size >= 10)
        val leaks = calls.filter { (_, line) -> banned.containsMatchIn(line) }
        assertEquals("voice log lines with a secret-looking word: $leaks", emptyList<Pair<String, String>>(), leaks)
    }

    @Test
    fun aFailedRequestLeavesOnlyItsClassAndStatusInTheBuffer() = runBlocking {
        val refused = IOException("Failed to connect to /127.0.0.1:1")
        VoiceLog.failed("Voice log not sent", refused)
        val server = ApiException(503, "upstream said https://private.example.com token=abc")
        VoiceLog.failed("Wake report not sent", server)
        VoiceLog.w("speech error: ${errorNote(server)}")
        val lines = VoiceLogBuffer.shared.snapshot().joinToString("\n")
        assertTrue(lines, lines.contains("Voice log not sent: IOException"))
        assertTrue(lines, lines.contains("Wake report not sent: ApiException status=503"))
        listOf("127.0.0.1", "Failed to connect", "private.example", "token", "upstream").forEach {
            assertFalse("$it leaked into $lines", lines.contains(it))
        }
    }

    private fun closedPortServer(): UtubotApi {
        val port = ServerSocket(0).use { it.localPort }
        return UtubotApi(UtubotApi.parseBaseUrl("http://127.0.0.1:$port")!!, "utb_phone")
    }

    @Test
    fun aRealClosedPortUploadLogsOnlyTheClassNeverTheAddressOrTheRawError() = runBlocking {
        val api = closedPortServer()
        VoiceLog.i("recording end")
        val sent = sendLogged(VoiceLogSender(VoiceLogBuffer.shared, { api }, { "1" }, clock = { 0L }), VoiceLogTrigger.MicOpenFailed)
        assertFalse(sent)
        val lines = VoiceLogBuffer.shared.snapshot().joinToString("\n")
        assertTrue(lines, lines.contains("Voice log not sent: ConnectException"))
        listOf("127.0.0.1", "Failed to connect", "ConnectException:").forEach {
            assertFalse("$it leaked into $lines", lines.contains(it))
        }
    }

    @Test
    fun aRealClosedPortWakeReportLogsOnlyTheClassNeverTheAddressOrTheRawError() = runBlocking {
        val api = closedPortServer()
        val store = object : WakeCountStore {
            var counts = WakeCounts(triggers = 1)
            override fun add(counts: WakeCounts) { this.counts += counts }
            override fun pending() = counts
            override fun settle(uploaded: WakeCounts) { counts = WakeCounts() }
            override fun periodStartMs() = 0L
        }
        val context = ReportContext("1", 1, "model", 34, "hey jarvis", "v1", "normal")
        assertFalse(flushWakeReportLogged(WakeReporter(store, api, { context }, clock = { 1L })))
        val lines = VoiceLogBuffer.shared.snapshot().joinToString("\n")
        assertTrue(lines, lines.contains("Wake report not sent: ConnectException"))
        listOf("127.0.0.1", "Failed to connect", "ConnectException:").forEach {
            assertFalse("$it leaked into $lines", lines.contains(it))
        }
    }

    @Test
    fun theLinesAreStampedWithTheTime() {
        VoiceLog.i("hello")
        assertTrue(Regex("^\\d{2}:\\d{2}:\\d{2}\\.\\d{3} I hello$").matches(VoiceLogBuffer.shared.snapshot().single()))
    }

    @Test
    fun theWindowIsSharedAcrossSendersAndOpens() = runBlocking {
        var now = 1_000_000L
        val api = LogApi()
        val buffer = VoiceLogBuffer(capacity = 10).also { it.add("I one") }
        assertTrue(VoiceLogSender(buffer, { api }, { "1" }, clock = { now }).sendFor(VoiceLogTrigger.MicOpenFailed))
        now += 1_000
        val reopened = VoiceLogSender(buffer, { api }, { "1" }, clock = { now })
        assertFalse("a second microphone open shares the window", reopened.sendFor(VoiceLogTrigger.MicOpenFailed))
        assertFalse(reopened.sendFor(VoiceLogTrigger.ResumeFailed))
        assertEquals(1, api.sent.size)
    }

    @Test
    fun anEmptyBufferSendsNothingAndTakesNoWindow() = runBlocking {
        var now = 0L
        val api = LogApi()
        val buffer = VoiceLogBuffer(capacity = 10)
        val sender = VoiceLogSender(buffer, { api }, { "1" }, clock = { now })
        assertFalse(sender.sendFor(VoiceLogTrigger.MicOpenFailed))
        assertFalse(sender.sendNow())
        buffer.add("I late")
        assertTrue("the window was not used by the empty buffer", sender.sendFor(VoiceLogTrigger.MicOpenFailed))
        assertEquals(1, api.sent.size)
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
        assertFalse("nothing logged yet", sender.sendNow())
        assertTrue(api.sent.isEmpty())
        buffer.add("I one")
        buffer.add("W two")
        assertTrue(sender.sendNow())
        assertTrue(sender.sendFor(VoiceLogTrigger.SilentMicrophone))
        assertEquals(2, api.sent.size)
        assertEquals("I one\nW two", api.sent.first().first)
    }
}
