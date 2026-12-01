package dev.utubot.phone.state

import dev.utubot.phone.data.Pairing
import dev.utubot.phone.model.Ask
import dev.utubot.phone.model.AskCreated
import dev.utubot.phone.model.ScreenState
import dev.utubot.phone.model.ScreenView
import dev.utubot.phone.net.ApiException
import dev.utubot.phone.net.PhoneApi
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.test.TestScope
import kotlinx.coroutines.test.advanceTimeBy
import kotlinx.coroutines.test.runCurrent
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

private class FakeApi : PhoneApi {
    val screens = Channel<Result<ScreenView>>(Channel.UNLIMITED)
    val frames = ArrayDeque<ByteArray?>()
    val asksLists = ArrayDeque<List<Ask>>()
    val askFrames = mutableMapOf<String, ByteArray>()
    var askError: Exception? = null
    val screenWaits = mutableListOf<Int?>()
    val screenHaves = mutableListOf<Int?>()
    var frameCalls = 0
    var askCalls = 0

    override suspend fun screen(waitMs: Int?, have: Int?): ScreenView {
        screenWaits += waitMs
        screenHaves += have
        return screens.receive().getOrThrow()
    }

    override suspend fun frame(): ByteArray? {
        frameCalls++
        return frames.removeFirstOrNull()
    }

    override suspend fun ask(question: String): AskCreated = AskCreated("a1", "queued")

    override suspend fun asks(): List<Ask> {
        askCalls++
        askError?.let { throw it }
        return asksLists.removeFirstOrNull() ?: emptyList()
    }

    override suspend fun frameUrl(path: String): ByteArray? = askFrames[path]
}

class PhoneModelTest {
    private val pairing = Pairing("http://utubot.example.com", "utb_phone", "owner")

    private fun TestScope.model(api: FakeApi, now: () -> Long = { 0L }) =
        PhoneModel(backgroundScope, { api }, now)

    private fun playing(title: String, paused: Boolean? = null) =
        Result.success(ScreenView(rev = 1, state = ScreenState(title = title, kind = "player", positionS = 5.0, durationS = 100.0, paused = paused)))

    @Test
    fun screenAndFrameShowUpWhenTheStateChanges() = runTest {
        val api = FakeApi()
        api.frames += byteArrayOf(1, 2, 3)
        val model = model(api)

        model.connect(pairing)
        model.resume()
        api.screens.send(playing("Film"))
        runCurrent()

        assertEquals("Film", model.ui.value.screen!!.title)
        assertEquals(listOf<Byte>(1, 2, 3), model.ui.value.frame!!.toList())
        assertEquals(1, model.ui.value.frameSerial)
        assertEquals(listOf<Int?>(SCREEN_WAIT_MS), api.screenWaits.take(1))
        model.pause()
    }

    @Test
    fun connectDoesNotStartThePollUntilResumeRuns() = runTest {
        val api = FakeApi()
        val model = model(api)

        model.connect(pairing)
        api.screens.send(playing("Film"))
        runCurrent()
        assertNull(model.ui.value.screen)

        model.resume()
        api.screens.send(playing("Film"))
        runCurrent()
        assertEquals("Film", model.ui.value.screen!!.title)
        model.pause()
    }

    @Test
    fun theScreenLongPollSendsTheLastRevAsHave() = runTest {
        val api = FakeApi()
        val model = model(api)

        model.connect(pairing)
        model.resume()
        api.screens.send(Result.success(ScreenView(rev = 5, state = ScreenState(title = "Film", kind = "player", paused = false))))
        runCurrent()
        assertEquals(listOf<Int?>(null), api.screenHaves)

        api.screens.send(Result.success(ScreenView(rev = 6, state = ScreenState(title = "Film", kind = "player", paused = false))))
        advanceTimeBy(MIN_SCREEN_POLL_MS)
        runCurrent()
        assertEquals(listOf<Int?>(null, 5), api.screenHaves)
        model.pause()
    }

    @Test
    fun whilePlayingTheFrameIsRefreshedAtMostEveryFiveSeconds() = runTest {
        val api = FakeApi()
        var now = 0L
        repeat(3) { api.frames += byteArrayOf(9) }
        val model = model(api) { now }

        model.connect(pairing)
        model.resume()
        api.screens.send(playing("Film", paused = false))
        runCurrent()
        assertEquals(1, api.frameCalls)

        now = 4_999
        advanceTimeBy(MIN_SCREEN_POLL_MS)
        api.screens.send(playing("Film", paused = false))
        runCurrent()
        assertEquals(1, api.frameCalls)

        now = 5_000
        advanceTimeBy(MIN_SCREEN_POLL_MS)
        api.screens.send(playing("Film", paused = false))
        runCurrent()
        assertEquals(2, api.frameCalls)
        model.pause()
    }

    @Test
    fun aPositionTickWhilePlayingDoesNotRefreshTheFrameBeforeFiveSeconds() = runTest {
        val api = FakeApi()
        var now = 0L
        repeat(3) { api.frames += byteArrayOf(9) }
        val model = model(api) { now }

        model.connect(pairing)
        model.resume()
        api.screens.send(Result.success(ScreenView(rev = 1, state = ScreenState(title = "Film", kind = "player", positionS = 5.0, paused = false))))
        runCurrent()
        assertEquals(1, api.frameCalls)

        for (tick in 1..4) {
            now = tick * 1_000L
            advanceTimeBy(MIN_SCREEN_POLL_MS)
            api.screens.send(Result.success(ScreenView(rev = 1, state = ScreenState(title = "Film", kind = "player", positionS = 5.0 + tick, paused = false))))
            runCurrent()
        }
        assertEquals(1, api.frameCalls)

        now = 5_000
        advanceTimeBy(MIN_SCREEN_POLL_MS)
        api.screens.send(Result.success(ScreenView(rev = 1, state = ScreenState(title = "Film", kind = "player", positionS = 10.0, paused = false))))
        runCurrent()
        assertEquals(2, api.frameCalls)
        model.pause()
    }

    @Test
    fun aPausedScreenWithOnlyAPositionChangeKeepsTheFrame() = runTest {
        val api = FakeApi()
        val model = model(api)

        model.connect(pairing)
        model.resume()
        api.screens.send(Result.success(ScreenView(rev = 1, state = ScreenState(title = "Film", kind = "player", positionS = 5.0, paused = true))))
        runCurrent()
        assertEquals(1, api.frameCalls)

        advanceTimeBy(MIN_SCREEN_POLL_MS)
        api.screens.send(Result.success(ScreenView(rev = 1, state = ScreenState(title = "Film", kind = "player", positionS = 9.0, paused = true))))
        runCurrent()
        assertEquals(1, api.frameCalls)
        model.pause()
    }

    @Test
    fun aQuestionThatNeverGetsAnAnswerEndsAsFailedAfterTenMinutes() = runTest {
        val api = FakeApi()
        var clock = 0L
        api.asksLists += listOf(Ask("a1", status = "queued"))
        val model = model(api) { clock }

        model.connect(pairing)
        model.ask("")
        runCurrent()
        repeat(250) {
            clock += 3_000
            advanceTimeBy(3_000)
            runCurrent()
        }
        val ask = model.ui.value.asks.single()
        assertEquals("failed", ask.status)
        val calls = api.askCalls
        advanceTimeBy(60_000)
        runCurrent()
        assertEquals(calls, api.askCalls)
        model.pause()
    }

    @Test
    fun asksGoQueuedToDoneWhileTheTaskIsOpen() = runTest {
        val api = FakeApi()
        api.asksLists += listOf(Ask("a1", status = "queued"))
        api.asksLists += listOf(Ask("a1", status = "working"))
        api.asksLists += listOf(Ask("a1", status = "done", answer = "**Film**", frameUrl = "/v1/me/screen/frame?device=tv"))
        api.askFrames["/v1/me/screen/frame?device=tv"] = byteArrayOf(7)
        val model = model(api)

        model.connect(pairing)
        model.ask("")
        runCurrent()
        assertEquals("queued", model.ui.value.asks.single().status)
        assertEquals(false, model.ui.value.asking)

        advanceTimeBy(3_000)
        runCurrent()
        assertEquals("working", model.ui.value.asks.single().status)

        advanceTimeBy(3_000)
        runCurrent()
        assertEquals("done", model.ui.value.asks.single().status)
        assertEquals("**Film**", model.ui.value.asks.single().answer)
        assertEquals(listOf<Byte>(7), model.ui.value.askFrames["a1"]!!.toList())
        assertEquals(3, api.askCalls)
        model.pause()
    }

    @Test
    fun errorsAreOneLineAndTheScreenPollGoesOn() = runTest {
        val api = FakeApi()
        val model = model(api)

        model.connect(pairing)
        model.resume()
        api.screens.send(Result.failure(ApiException(500, "down")))
        runCurrent()
        assertEquals("down", model.ui.value.error)

        advanceTimeBy(1_000)
        api.screens.send(playing("Back"))
        runCurrent()
        assertEquals("Back", model.ui.value.screen!!.title)
        assertNull(model.ui.value.error)
        model.pause()
    }

    @Test
    fun backoffGrowsOnRepeatedErrors() = runTest {
        val api = FakeApi()
        val model = model(api)

        model.connect(pairing)
        model.resume()
        api.screens.send(Result.failure(ApiException(500, "down")))
        runCurrent()
        assertEquals(1, api.screenWaits.size)

        advanceTimeBy(999)
        runCurrent()
        assertEquals(1, api.screenWaits.size)

        advanceTimeBy(1)
        runCurrent()
        assertEquals(2, api.screenWaits.size)

        api.screens.send(Result.failure(ApiException(500, "down")))
        runCurrent()
        advanceTimeBy(1_999)
        runCurrent()
        assertEquals(2, api.screenWaits.size)
        advanceTimeBy(1)
        runCurrent()
        assertEquals(3, api.screenWaits.size)
        model.pause()
    }

    @Test
    fun aRevokedTokenStopsTheScreenPollAndSaysToPairAgain() = runTest {
        val api = FakeApi()
        val model = model(api)

        model.connect(pairing)
        model.resume()
        api.screens.send(Result.failure(ApiException(401, "Not paired any more. Pair this phone again.")))
        runCurrent()
        advanceTimeBy(60_000)
        runCurrent()

        assertEquals(1, api.screenWaits.size)
        assertEquals("Not paired any more. Pair this phone again.", model.ui.value.error)
        model.pause()
    }

    @Test
    fun aRevokedTokenStopsTheAskPollToo() = runTest {
        val api = FakeApi()
        val model = model(api)
        api.askError = ApiException(401, "Not paired any more. Pair this phone again.")

        model.connect(pairing)
        model.ask("")
        runCurrent()
        val callsAfterFirst = api.askCalls
        advanceTimeBy(15_000L)
        runCurrent()

        assertEquals(callsAfterFirst, api.askCalls)
        assertEquals("Not paired any more. Pair this phone again.", model.ui.value.error)
        model.pause()
    }

    @Test
    fun aServerThatAnswersAtOnceIsNotPolledFasterThanOncePerSecond() = runTest {
        val api = FakeApi()
        val model = model(api)

        model.connect(pairing)
        model.resume()
        repeat(3) { api.screens.send(playing("Film")) }
        runCurrent()
        assertEquals(1, api.screenWaits.size)

        advanceTimeBy(MIN_SCREEN_POLL_MS - 1)
        runCurrent()
        assertEquals(1, api.screenWaits.size)

        advanceTimeBy(1)
        runCurrent()
        assertEquals(2, api.screenWaits.size)
        model.pause()
    }

    @Test
    fun answersSavedBeforeTheAppStartedStayVisible() = runTest {
        val model = model(FakeApi())
        model.setAsks(listOf(Ask("old", status = "done", answer = "kept")))
        model.connect(pairing)
        assertEquals("kept", model.ui.value.asks.single().answer)
    }

    @Test
    fun mergeKeepsOldAnswersAndPutsNewFirst() {
        val old = listOf(Ask("a1", status = "working"), Ask("a2", status = "failed", error = "x"))
        val fresh = listOf(Ask("a1", status = "done", answer = "new"), Ask("a3", status = "queued"))
        val merged = mergeAsks(old, fresh)

        assertEquals(listOf("a1", "a3", "a2"), merged.map { it.id })
        assertEquals("new", merged.first().answer)
    }

    @Test
    fun backoffDoublesAndCapsAtThirtySeconds() {
        assertEquals(0L, backoffMs(0))
        assertEquals(1_000L, backoffMs(1))
        assertEquals(2_000L, backoffMs(2))
        assertEquals(16_000L, backoffMs(5))
        assertEquals(30_000L, backoffMs(9))
    }

    @Test
    fun frameRefreshRules() {
        assertTrue(shouldRefreshFrame(changed = true, playing = false, sinceLastMs = 0))
        assertTrue(shouldRefreshFrame(changed = false, playing = true, sinceLastMs = 5_000))
        assertEquals(false, shouldRefreshFrame(changed = false, playing = true, sinceLastMs = 4_999))
        assertEquals(false, shouldRefreshFrame(changed = false, playing = false, sinceLastMs = 60_000))
    }

    @Test
    fun openAsksAreQueuedOrWorking() {
        assertTrue(hasOpenAsk(listOf(Ask("a", status = "queued"))))
        assertTrue(hasOpenAsk(listOf(Ask("a", status = "working"))))
        assertEquals(false, hasOpenAsk(listOf(Ask("a", status = "done"), Ask("b", status = "failed"))))
    }
}
