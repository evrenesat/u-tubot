package dev.utubot.phone.net

import dev.utubot.phone.data.Pairing
import dev.utubot.phone.state.PhoneModel
import dev.utubot.phone.state.PhoneUi
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.runBlocking
import okhttp3.mockwebserver.Dispatcher
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okhttp3.mockwebserver.RecordedRequest
import okio.Buffer
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import java.util.concurrent.ConcurrentHashMap

private class ScriptedServer : Dispatcher() {
    private val scripts = ConcurrentHashMap<String, ArrayDeque<MockResponse>>()
    val seen = mutableListOf<String>()

    fun on(route: String, vararg responses: MockResponse) {
        scripts.getOrPut(route) { ArrayDeque() }.addAll(responses)
    }

    override fun dispatch(request: RecordedRequest): MockResponse {
        val route = "${request.method} ${request.requestUrl!!.encodedPath}"
        synchronized(seen) { seen += route }
        return scripts[route]?.removeFirstOrNull() ?: MockResponse().setResponseCode(404).setBody("""{"error":"no route"}""")
    }
}

class PhoneFlowTest {
    private lateinit var server: MockWebServer
    private val script = ScriptedServer()

    @Before
    fun setUp() {
        server = MockWebServer()
        server.dispatcher = script
        server.start()
    }

    @After
    fun tearDown() {
        server.shutdown()
    }

    private fun awaitUi(model: PhoneModel, what: String, done: (PhoneUi) -> Boolean) {
        val deadline = System.currentTimeMillis() + 10_000
        while (!done(model.ui.value)) {
            check(System.currentTimeMillis() < deadline) { "timed out waiting for $what: ${model.ui.value}" }
            Thread.sleep(20)
        }
    }

    private fun png(vararg bytes: Byte) = MockResponse().setBody(Buffer().write(bytes))

    @Test
    fun pairShowsTheTvStateWithItsFrameAndAnAskGoesQueuedToDone() = runBlocking {
        val base = server.url("/")
        script.on("POST /v1/pair", MockResponse().setBody("""{"token":"utb_phone","user":"owner"}"""))
        script.on(
            "GET /v1/me/screen",
            MockResponse().setBody("""{"title":"Film","kind":"player","position_s":62.5,"duration_s":5400,"playing":true}"""),
        )
        script.on("GET /v1/me/screen/frame", png(1, 2, 3))
        script.on("POST /v1/me/screen/ask", MockResponse().setResponseCode(202).setBody("""{"id":"a1","status":"queued"}"""))
        script.on(
            "GET /v1/me/screen/asks",
            MockResponse().setBody("""{"asks":[{"id":"a1","question":"","status":"queued"}]}"""),
            MockResponse().setBody("""{"asks":[{"id":"a1","question":"","status":"done","answer":"**Film**","frame":true}]}"""),
        )
        script.on("GET /v1/me/screen/asks/a1/frame", png(7))

        val answer = UtubotApi(base, null).pair("123456", "Phone")
        val pairing = Pairing(base.toString().trimEnd('/'), answer.token, answer.user)
        assertEquals("utb_phone", pairing.token)

        val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
        try {
            val model = PhoneModel(scope, { UtubotApi(base, it.token) })
            model.connect(pairing)
            model.resume()
            awaitUi(model, "the TV state with its frame") { it.screen != null && it.frame != null }
            assertEquals("Film", model.ui.value.screen!!.title)
            assertEquals(listOf<Byte>(1, 2, 3), model.ui.value.frame!!.toList())

            model.ask("") {}
            awaitUi(model, "the queued ask") { it.asks.singleOrNull()?.status == "queued" }
            awaitUi(model, "the done ask") { it.asks.singleOrNull()?.status == "done" }
            val done = model.ui.value.asks.single()
            assertEquals("**Film**", done.answer)
            awaitUi(model, "the ask frame") { it.askFrames["a1"] != null }
            assertEquals(listOf<Byte>(7), model.ui.value.askFrames["a1"]!!.toList())
            model.pause()
        } finally {
            scope.cancel()
        }

        assertTrue(script.seen.contains("POST /v1/pair"))
        assertTrue(script.seen.contains("GET /v1/me/screen"))
        assertTrue(script.seen.contains("GET /v1/me/screen/frame"))
        assertTrue(script.seen.contains("POST /v1/me/screen/ask"))
        assertTrue(script.seen.contains("GET /v1/me/screen/asks/a1/frame"))
    }
}
