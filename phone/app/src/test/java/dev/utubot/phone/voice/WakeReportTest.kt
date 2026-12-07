package dev.utubot.phone.voice

import dev.utubot.phone.model.Ask
import dev.utubot.phone.model.AskCreated
import dev.utubot.phone.model.ScreenView
import dev.utubot.phone.net.PhoneApi
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.int
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

private class MemoryStore : WakeCountStore {
    var counts = WakeCounts()
    override fun add(counts: WakeCounts) { this.counts += counts }
    override fun pending() = counts
    override fun settle(uploaded: WakeCounts) {
        counts = WakeCounts(
            counts.listeningMs - uploaded.listeningMs,
            counts.triggers - uploaded.triggers,
            counts.falseTriggers - uploaded.falseTriggers,
            counts.overruns - uploaded.overruns,
            counts.bargeInTriggers - uploaded.bargeInTriggers,
            counts.bargeInFalseTriggers - uploaded.bargeInFalseTriggers,
        )
    }
    override fun periodStartMs() = 1_000L
}

private class ReportApi(private val fail: Boolean = false) : PhoneApi {
    val bodies = mutableListOf<String>()
    override suspend fun screen(waitMs: Int?, have: Int?) = ScreenView()
    override suspend fun frame(): ByteArray? = null
    override suspend fun ask(question: String): AskCreated = error("unused")
    override suspend fun asks(): List<Ask> = emptyList()
    override suspend fun frameUrl(path: String): ByteArray? = null
    override suspend fun uploadReport(json: String) {
        if (fail) throw java.io.IOException("offline")
        bodies += json
    }
}

class WakeReportTest {
    private val context = ReportContext("0.3.5", 8, "SM-G556B", 35, "hey jarvis", "0.1", "Medium")

    @Test
    fun theReportIsTheDeviceReportWithAWakeObjectOfCountersOnly() {
        val body = wakeReportBody(context, WakeCounts(7_200_000, 5, 2, 1, 4, 3), 1_000, 9_000)
        val doc = Json.parseToJsonElement(body).jsonObject
        assertEquals(1, doc["schema"]!!.jsonPrimitive.int)
        assertEquals("phone", doc["app"]!!.jsonObject["flavor"]!!.jsonPrimitive.content)
        assertEquals("0.3.5", doc["app"]!!.jsonObject["version"]!!.jsonPrimitive.content)
        val wake = doc["wake"]!!.jsonObject
        assertEquals(7200, wake["listening_s"]!!.jsonPrimitive.int)
        assertEquals(5, wake["triggers"]!!.jsonPrimitive.int)
        assertEquals(2, wake["false_triggers"]!!.jsonPrimitive.int)
        assertEquals("barge-ins are reported apart", 4, wake["barge_in_triggers"]!!.jsonPrimitive.int)
        assertEquals(3, wake["barge_in_false_triggers"]!!.jsonPrimitive.int)
        assertEquals("hey jarvis", wake["phrase"]!!.jsonPrimitive.content)
        assertEquals(setOf("phrase", "model_version", "sensitivity", "listening_s", "triggers", "false_triggers", "overruns", "barge_in_triggers", "barge_in_false_triggers", "period_start_ms", "period_end_ms", "events"), wake.keys)
    }

    @Test
    fun aConfirmedUploadSettlesTheCountsAndAFailedOneKeepsThem() = runBlocking {
        val store = MemoryStore().apply { add(WakeCounts(60_000, 1, 1, 0)) }
        val down = WakeReporter(store, ReportApi(fail = true), { context })
        runCatching { down.flush() }
        assertEquals(1, store.counts.triggers)
        val api = ReportApi()
        assertTrue(WakeReporter(store, api, { context }).flush())
        assertEquals(1, api.bodies.size)
        assertTrue(store.counts.isEmpty)
        assertFalse("nothing pending, nothing sent", WakeReporter(store, api, { context }).flush())
        assertEquals(1, api.bodies.size)
    }
}
