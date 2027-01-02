package dev.utubot.phone.net

import kotlinx.coroutines.runBlocking
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Before
import org.junit.Test

class UtubotApiTest {
    private lateinit var server: MockWebServer

    @Before
    fun setUp() {
        server = MockWebServer()
        server.start()
    }

    @After
    fun tearDown() {
        server.shutdown()
    }

    private fun api(token: String? = "utb_phone") = UtubotApi(server.url("/"), token)

    @Test
    fun pairPostsCodeAndDeviceNameAndReadsToken() = runBlocking {
        server.enqueue(MockResponse().setBody("""{"token":"utb_abc","user":"owner"}"""))
        val answer = api(token = null).pair("123456", "Phone")

        assertEquals("utb_abc", answer.token)
        assertEquals("owner", answer.user)
        val request = server.takeRequest()
        assertEquals("POST", request.method)
        assertEquals("/v1/pair", request.requestUrl!!.encodedPath)
        assertEquals("""{"code":"123456","device":"Phone"}""", request.body.readUtf8())
        assertNull(request.headers["Authorization"])
    }

    @Test
    fun unauthorizedSaysToPairAgain() = runBlocking {
        server.enqueue(MockResponse().setResponseCode(401).setBody("""{"error":"unauthorized"}"""))
        try {
            api().pair("123456", "Phone")
            fail("expected ApiException")
        } catch (e: ApiException) {
            assertEquals(401, e.status)
            assertEquals("Not paired any more. Pair this phone again.", e.message)
        }
    }

    @Test
    fun serverErrorIsOneLine() = runBlocking {
        server.enqueue(MockResponse().setResponseCode(500).setBody("{\"error\":\"boom\\nsecond line\"}"))
        try {
            api().pair("123456", "Phone")
            fail("expected ApiException")
        } catch (e: ApiException) {
            assertEquals("boom", e.message)
        }
    }

    @Test
    fun badAnswerIsAnApiErrorNotACrash() = runBlocking {
        server.enqueue(MockResponse().setBody("<html>"))
        try {
            api().pair("123456", "Phone")
            fail("expected ApiException")
        } catch (e: ApiException) {
            assertEquals("Unexpected answer from the server", e.message)
        }
    }

    @Test
    fun aPrefixedServerKeepsThePrefixOnEveryRequest() = runBlocking {
        val api = UtubotApi(server.url("/u"), "utb_phone")
        server.enqueue(MockResponse().setBody("""{"token":"utb_abc"}"""))
        server.enqueue(MockResponse().setBody("{}"))

        api.pair("123456", "Phone")
        api.uploadReport("{}")

        assertEquals("/u/v1/pair", server.takeRequest().path)
        assertEquals("/u/v1/device/reports", server.takeRequest().path)
    }

    @Test
    fun parseBaseUrlAcceptsBareHostsAndRejectsEmpty() {
        assertEquals("https://utubot.example.com/", UtubotApi.parseBaseUrl("utubot.example.com")!!.toString())
        assertEquals("https://utubot.example.com/x/", UtubotApi.parseBaseUrl(" https://utubot.example.com/x/ ")!!.toString())
        assertEquals("https://utubot.example.com/x/", UtubotApi.parseBaseUrl("https://utubot.example.com/x")!!.toString())
        assertEquals("https://127.0.0.1:8790/", UtubotApi.parseBaseUrl("127.0.0.1:8790")!!.toString())
        assertNull(UtubotApi.parseBaseUrl("   "))
        assertNull(UtubotApi.parseBaseUrl("http://"))
    }

    @Test
    fun plainHttpIsSeenBeforeTheAddressParses() {
        assertTrue(UtubotApi.isPlainHttp("http://utubot.example.com"))
        assertTrue(UtubotApi.isPlainHttp(" http://127.0.0.1:8790 "))
        assertFalse(UtubotApi.isPlainHttp("utubot.example.com"))
        assertFalse(UtubotApi.isPlainHttp("https://utubot.example.com"))
        assertFalse(UtubotApi.isPlainHttp("   "))
    }

    @Test
    fun settingsIndexAsksTheServerWithTheQueryAndTokenAndReadsRankedHits() = runBlocking {
        server.enqueue(MockResponse().setBody("""{"schema_version":3,"query":"voice theme","results":[{"key":"phone.theme_mode","title":"Theme","path":"Theme","help":"Light, dark or follow the phone's theme.","rank":"title","snippet":"Theme"},{"key":"phone.wake_word_enabled","title":"Wake word","path":"Voice","help":"Wake word \"hey jarvis\".","rank":"path","snippet":"Voice"}]}"""))
        val hits = api().settingsIndex("voice theme")

        assertEquals(listOf("phone.theme_mode", "phone.wake_word_enabled"), hits.map { it.key })
        assertEquals("Theme", hits[0].title)
        assertEquals("title", hits[0].rank)
        assertEquals("Voice", hits[1].path)
        val request = server.takeRequest()
        assertEquals("GET", request.method)
        assertEquals("/v1/settings/index", request.requestUrl!!.encodedPath)
        assertEquals("voice theme", request.requestUrl!!.queryParameter("q"))
        assertEquals("Bearer utb_phone", request.headers["Authorization"])
    }

    @Test
    fun settingsIndexFailureIsAnApiErrorSoThePhoneFallsBackToItsLocalList() = runBlocking {
        server.enqueue(MockResponse().setResponseCode(503).setBody("Busy, try again"))
        try {
            api().settingsIndex("theme")
            fail("expected ApiException")
        } catch (e: ApiException) {
            assertEquals(503, e.status)
            assertEquals("Busy, try again", e.message)
        }
        Unit
    }

    @Test
    fun speechUploadsWavAsMultipartWithTokenAndLanguage() = runBlocking {
        server.enqueue(MockResponse().setBody("""{"text":" what is this ","language":"tr"}"""))
        val spoken = api().speech(byteArrayOf(1, 2, 3, 4), "tr")

        assertEquals(Spoken("what is this", "tr"), spoken)
        val request = server.takeRequest()
        assertEquals("POST", request.method)
        assertEquals("/v1/speech", request.requestUrl!!.encodedPath)
        assertEquals("Bearer utb_phone", request.headers["Authorization"])
        assertTrue(request.headers["Content-Type"]!!.startsWith("multipart/form-data"))
        val body = request.body.readUtf8()
        assertTrue(body.contains("""name="audio"; filename="recording.wav""""))
        assertTrue(body.contains("""name="language""""))
    }

    @Test
    fun speechReadsTheHeardLanguageAndNoneWhenTheServerSaysNoLanguage() = runBlocking {
        server.enqueue(MockResponse().setBody("""{"text":"wat is dit","language":"nl-NL"}"""))
        server.enqueue(MockResponse().setBody("""{"text":"wat is dit"}"""))
        server.enqueue(MockResponse().setBody("""{"text":"wat is dit","language":null}"""))

        assertEquals("nl-NL", api().speech(byteArrayOf(1), null).language)
        assertNull(api().speech(byteArrayOf(1), null).language)
        assertNull(api().speech(byteArrayOf(1), null).language)
    }

    @Test
    fun speechShowsPlainErrorMessage() = runBlocking {
        server.enqueue(MockResponse().setResponseCode(503).setBody("Busy, try again\nlater"))
        try {
            api().speech(byteArrayOf(1, 2), null)
            fail("expected error")
        } catch (e: ApiException) {
            assertEquals("Busy, try again", e.message)
        }
        Unit
    }
}
