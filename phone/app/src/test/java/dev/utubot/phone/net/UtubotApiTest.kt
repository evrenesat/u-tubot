package dev.utubot.phone.net

import kotlinx.coroutines.runBlocking
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Before
import org.junit.Test
import okio.Buffer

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
    fun screenSendsBearerTokenAndParsesState() = runBlocking {
        server.enqueue(
            MockResponse().setBody(
                """{"rev":7,"device":"tv","age_s":3,"state":{"title":"Film","screen":"player","position_s":62.5,"duration_s":5400,"paused":false,"extra":1}}""",
            ),
        )
        val view = api().screen(waitMs = 25_000)

        assertEquals(7, view.rev)
        val state = view.state!!
        assertEquals("Film", state.title)
        assertEquals("player", state.kind)
        assertEquals(62.5, state.positionS!!, 0.0)
        assertEquals(5400.0, state.durationS!!, 0.0)
        assertTrue(state.playing)
        val request = server.takeRequest()
        assertEquals("/v1/me/screen?wait_ms=25000", request.path)
        assertEquals("Bearer utb_phone", request.headers["Authorization"])
    }

    @Test
    fun theScreenPollSendsHaveWhenGivenIt() = runBlocking {
        server.enqueue(MockResponse().setBody("""{"rev":3,"state":{"title":"Film","screen":"player","paused":true}}"""))
        api().screen(waitMs = 25_000, have = 3)

        assertEquals("/v1/me/screen?wait_ms=25000&have=3", server.takeRequest().path)
    }

    @Test
    fun frameIsNullWhenTheTvHasNoneYet() = runBlocking {
        server.enqueue(MockResponse().setResponseCode(404).setBody("""{"error":"no frame"}"""))
        assertNull(api().frame())
    }

    @Test
    fun frameBytesAreReturnedAsIs() = runBlocking {
        val png = byteArrayOf(0x89.toByte(), 0x50, 0x4E, 0x47)
        server.enqueue(MockResponse().setBody(Buffer().write(png)))
        assertEquals(png.toList(), api().frame()!!.toList())
        assertEquals("/v1/me/screen/frame", server.takeRequest().requestUrl!!.encodedPath)
    }

    @Test
    fun askPostsTheQuestionAndReadsTheId() = runBlocking {
        server.enqueue(MockResponse().setResponseCode(202).setBody("""{"id":"a1","status":"queued"}"""))
        val created = api().ask("")

        assertEquals("a1", created.id)
        val request = server.takeRequest()
        assertEquals("POST", request.method)
        assertEquals("/v1/me/screen/ask", request.requestUrl!!.encodedPath)
        assertEquals("""{"question":""}""", request.body.readUtf8())
    }

    @Test
    fun asksListsAnswersWithStatus() = runBlocking {
        server.enqueue(
            MockResponse().setBody(
                """{"asks":[{"id":"a1","question":"","status":"done","answer":"**Film**","frame_url":"/v1/me/screen/frame?device=tv","created_at":1700000000.0,"updated_at":1700000001.0}]}""",
            ),
        )
        val asks = api().asks()

        assertEquals(1, asks.size)
        assertEquals("done", asks[0].status)
        assertEquals("**Film**", asks[0].answer)
        assertEquals("/v1/me/screen/frame?device=tv", asks[0].frameUrl)
        assertEquals(1700000000.0, asks[0].createdAt!!, 0.0)
    }

    @Test
    fun unauthorizedSaysToPairAgain() = runBlocking {
        server.enqueue(MockResponse().setResponseCode(401).setBody("""{"error":"unauthorized"}"""))
        try {
            api().screen()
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
            api().asks()
            fail("expected ApiException")
        } catch (e: ApiException) {
            assertEquals("boom", e.message)
        }
    }

    @Test
    fun badAnswerIsAnApiErrorNotACrash() = runBlocking {
        server.enqueue(MockResponse().setBody("<html>"))
        try {
            api().asks()
            fail("expected ApiException")
        } catch (e: ApiException) {
            assertEquals("Unexpected answer from the server", e.message)
        }
    }

    @Test
    fun aPrefixedServerKeepsThePrefixOnEveryRequest() = runBlocking {
        val api = UtubotApi(server.url("/u"), "utb_phone")
        server.enqueue(MockResponse().setBody("""{"rev":1,"state":{"title":"Film","screen":"player","paused":true}}"""))
        server.enqueue(MockResponse().setResponseCode(202).setBody("""{"id":"a1","status":"queued"}"""))
        server.enqueue(MockResponse().setBody(Buffer().write(byteArrayOf(1))))

        api.screen(waitMs = null)
        api.ask("")
        api.frame()

        assertEquals("/u/v1/me/screen", server.takeRequest().path)
        assertEquals("/u/v1/me/screen/ask", server.takeRequest().path)
        assertEquals("/u/v1/me/screen/frame", server.takeRequest().path)
    }

    @Test
    fun askFrameResolvesAgainstTheServerPrefixNotTheRoot() = runBlocking {
        val api = UtubotApi(server.url("/u"), "utb_phone")
        server.enqueue(MockResponse().setBody(Buffer().write(byteArrayOf(1, 2, 3))))

        api.frameUrl("/v1/me/screen/frame?device=tv")

        assertEquals("/u/v1/me/screen/frame?device=tv", server.takeRequest().path)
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
    fun speechUploadsWavAsMultipartWithTokenAndLanguage() = runBlocking {
        server.enqueue(MockResponse().setBody("""{"text":" what is this "}"""))
        val text = api().speech(byteArrayOf(1, 2, 3, 4), "tr")

        assertEquals("what is this", text)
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

    @Test
    fun speechWithNoVoiceIsTheNoSpeechMessage() = runBlocking {
        server.enqueue(MockResponse().setResponseCode(422).setBody("""{"error":"no_speech"}"""))
        try {
            api().speech(byteArrayOf(1, 2), null)
            fail("expected error")
        } catch (e: ApiException) {
            assertEquals(422, e.status)
            assertEquals(NO_SPEECH_MESSAGE, e.message)
        }
    }
}
