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
    val screenQueries = mutableListOf<String>()

    fun on(route: String, vararg responses: MockResponse) {
        scripts.getOrPut(route) { ArrayDeque() }.addAll(responses)
    }

    /** A route is its method and path; a frame route also keeps its query, so the TV frame and an ask's frame never share a queue. */
    private fun routeOf(request: RecordedRequest): String {
        val url = request.requestUrl!!
        val query = if (url.encodedPath.endsWith("/frame")) url.encodedQuery?.let { "?$it" }.orEmpty() else ""
        return "${request.method} ${url.encodedPath}$query"
    }

    /** The last scripted response of a route repeats, so a poll that comes later than the script expected still gets an answer. */
    override fun dispatch(request: RecordedRequest): MockResponse {
        val route = routeOf(request)
        synchronized(seen) {
            seen += route
            if (route == "GET /v1/me/screen") screenQueries += request.requestUrl?.query.orEmpty()
        }
        val response = synchronized(scripts) {
            val queue = scripts[route] ?: return NO_ROUTE
            if (queue.size > 1) queue.removeFirst() else queue.firstOrNull()
        }
        return response ?: NO_ROUTE
    }

    private companion object {
        val NO_ROUTE: MockResponse = MockResponse().setResponseCode(404).setBody("""{"error":"no route"}""")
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

    private fun awaitQueried(what: String, done: () -> Boolean) {
        val deadline = System.currentTimeMillis() + 10_000
        while (!synchronized(script.seen) { done() }) {
            check(System.currentTimeMillis() < deadline) { "timed out waiting for $what" }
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
            MockResponse().setBody("""{"rev":1,"device":"tv","age_s":1,"state":{"title":"Film","screen":"player","position_s":62.5,"duration_s":5400,"paused":false}}"""),
        )
        script.on("GET /v1/me/screen/frame", png(1, 2, 3))
        script.on("GET /v1/me/screen/frame?device=tv", png(7))
        script.on("POST /v1/me/screen/ask", MockResponse().setResponseCode(202).setBody("""{"id":"a1","status":"queued"}"""))
        script.on(
            "GET /v1/me/screen/asks",
            MockResponse().setBody("""{"asks":[{"id":"a1","question":"","status":"queued","created_at":1700000000.0,"updated_at":1700000000.0}]}"""),
            MockResponse().setBody("""{"asks":[{"id":"a1","question":"","status":"done","answer":"**Film**","frame_url":"/v1/me/screen/frame?device=tv","created_at":1700000000.0,"updated_at":1700000005.0}]}"""),
        )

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
            awaitQueried("a screen poll that sends the revision it has") { script.screenQueries.any { it.contains("have=") } }
            model.pause()
        } finally {
            scope.cancel()
        }

        assertTrue(script.seen.contains("POST /v1/pair"))
        assertTrue(script.seen.contains("GET /v1/me/screen"))
        assertTrue(script.seen.contains("GET /v1/me/screen/frame"))
        assertTrue(script.seen.contains("GET /v1/me/screen/frame?device=tv"))
        assertTrue(script.seen.contains("POST /v1/me/screen/ask"))
        assertTrue(synchronized(script.seen) { script.screenQueries.any { it.contains("have=") } })
    }
}
