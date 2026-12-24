package dev.utubot.phone.update

import dev.utubot.phone.net.PhoneApi
import kotlinx.coroutines.test.runTest
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class VersionReportTest {
    private class FakeApi(private var fail: Boolean = false) : PhoneApi {
        val bodies = mutableListOf<String>()

        override suspend fun uploadReport(json: String) {
            if (fail) throw IllegalStateException("the server did not answer")
            bodies.add(json)
        }

        fun failNext() {
            fail = true
        }

        fun recover() {
            fail = false
        }
    }

    private class FakeStore : VersionReportStore {
        var reported: String? = null
        override fun reported() = reported

        override fun remember(version: String) {
            reported = version
        }
    }

    @Test
    fun theBodyIsTheDocumentedDeviceReportShape() {
        val doc = Json.parseToJsonElement(versionReportBody("0.3.6", 3006, "XCover7", 34)).jsonObject
        assertEquals(1, doc["schema"]?.jsonPrimitive?.content?.toInt())
        val app = doc["app"]?.jsonObject
        assertEquals("0.3.6", app?.get("version")?.jsonPrimitive?.content)
        assertEquals(3006, app?.get("code")?.jsonPrimitive?.content?.toInt())
        assertEquals("phone", app?.get("flavor")?.jsonPrimitive?.content)
        val device = doc["device"]?.jsonObject
        assertEquals("XCover7", device?.get("model")?.jsonPrimitive?.content)
        assertEquals(34, device?.get("sdk")?.jsonPrimitive?.content?.toInt())
        assertEquals(0, (doc["failures"] as JsonArray).size)
        assertEquals(0, (doc["events"] as JsonArray).size)
    }

    @Test
    fun aBuildIsToldOnce() = runTest {
        val api = FakeApi()
        val store = FakeStore()
        val reporter = VersionReporter(store, api)
        reporter.report("0.3.6", 3006, "XCover7", 34)
        reporter.report("0.3.6", 3006, "XCover7", 34)
        assertEquals(1, api.bodies.size)
        assertEquals("0.3.6", store.reported)
        reporter.report("0.3.7", 3007, "XCover7", 34)
        assertEquals(2, api.bodies.size)
        assertEquals("0.3.7", store.reported)
    }

    @Test
    fun aFailedSendIsToldAgainOnTheNextCheck() = runTest {
        val api = FakeApi()
        val store = FakeStore()
        val reporter = VersionReporter(store, api)
        api.failNext()
        reporter.report("0.3.6", 3006, "XCover7", 34)
        assertTrue(api.bodies.isEmpty())
        assertNull(store.reported)
        api.recover()
        reporter.report("0.3.6", 3006, "XCover7", 34)
        assertEquals(1, api.bodies.size)
        assertEquals("0.3.6", store.reported)
    }
}