package dev.utubot.phone.shell

import dev.utubot.phone.net.UtubotApi
import dev.utubot.phone.net.ApiException
import dev.utubot.phone.voice.Onset
import dev.utubot.phone.voice.Speaker
import dev.utubot.phone.voice.SpokenDetail
import dev.utubot.phone.voice.PlaybackGate
import dev.utubot.phone.voice.VoiceState
import dev.utubot.phone.voice.WakeMode
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.runBlocking
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Before
import org.junit.Test

private class RecordingSpeaker : Speaker {
    val spoken = mutableListOf<String>()
    var stops = 0
    override suspend fun speak(text: String) { spoken += text }
    override fun stop() { stops++ }
}

class WebLoginTest {
    private lateinit var server: MockWebServer

    @Before fun setUp() { server = MockWebServer().also { it.start() } }
    @After fun tearDown() { server.shutdown() }

    private fun api() = UtubotApi(server.url("/"), "utb_secret")

    @Test
    fun bearerTokenBecomesSessionCookies() = runBlocking {
        server.enqueue(MockResponse().setBody("""{"token":"wtl_abc","expires_in_s":60}"""))
        server.enqueue(
            MockResponse().setResponseCode(302).addHeader("Location", "/#/home")
                .addHeader("Set-Cookie", "utubot_session=xyz; Path=/; HttpOnly")
        )
        val cookies = api().webSession()
        assertEquals(listOf("utubot_session=xyz; Path=/; HttpOnly"), cookies)
        val first = server.takeRequest()
        assertEquals("POST /v1/web-login", "${first.method} ${first.path}")
        assertEquals("Bearer utb_secret", first.getHeader("Authorization"))
        val second = server.takeRequest()
        assertEquals("GET /web-login/wtl_abc", "${second.method} ${second.path}")
        assertEquals(2, server.requestCount)
    }

    @Test
    fun expiredLinkFails() = runBlocking {
        server.enqueue(MockResponse().setBody("""{"token":"wtl_abc"}"""))
        server.enqueue(MockResponse().setResponseCode(400).setBody("""{"error":"This sign-in link is invalid or expired"}"""))
        try {
            api().webSession()
            fail("expected failure")
        } catch (e: ApiException) {
            assertEquals(400, e.status)
        }
    }

    @Test
    fun unauthorizedTokenFails() = runBlocking {
        server.enqueue(MockResponse().setResponseCode(401).setBody("""{"error":"unauthorized"}"""))
        try {
            api().webSession()
            fail("expected failure")
        } catch (e: ApiException) {
            assertEquals(401, e.status)
        }
    }

    @Test
    fun phoneUrlIsUnderTheServer() {
        assertEquals("https://u.example.com/phone/?theme=auto&spoken=medium", phoneUrl(UtubotApi.parseBaseUrl("u.example.com")!!).toString())
        assertEquals("http://10.0.0.5:8080/phone/?theme=auto&spoken=medium", phoneUrl(UtubotApi.parseBaseUrl("http://10.0.0.5:8080")!!).toString())
    }

    @Test
    fun phoneUrlCarriesTheSpokenLevelSoThePageStartsWithIt() {
        val server = UtubotApi.parseBaseUrl("u.example.com")!!
        assertEquals(
            "https://u.example.com/phone/?theme=dark&spoken=off",
            phoneUrl(server, dev.utubot.phone.ui.ThemeMode.Night, dev.utubot.phone.voice.SpokenDetail.Off).toString(),
        )
        assertEquals(
            "https://u.example.com/phone/?theme=auto&spoken=full",
            phoneUrl(server, spoken = dev.utubot.phone.voice.SpokenDetail.Full).toString(),
        )
    }

    @Test
    fun phoneUrlCarriesEveryLevel() {
        val server = UtubotApi.parseBaseUrl("https://u.example.com")!!
        SpokenDetail.entries.forEach { level ->
            val url = phoneUrl(server, spoken = level)
            assertEquals(level.param, url.queryParameter(SPOKEN_QUERY))
            assertTrue(isPhonePage(url.toString(), server))
        }
    }

    @Test
    fun thePhonePageIsTheServersOwnPageUnderAnyPrefix() {
        val plain = UtubotApi.parseBaseUrl("https://u.example.com")!!
        val prefixed = UtubotApi.parseBaseUrl("https://u.example.com/utubot")!!
        assertTrue(isPhonePage("https://u.example.com/phone/", plain))
        assertTrue(isPhonePage("https://u.example.com/utubot/phone/", prefixed))
        assertFalse(isPhonePage("https://u.example.com/phone/", prefixed))
        assertFalse(isPhonePage("https://u.example.com/utubot/phone/", plain))
    }

    @Test
    fun theQueryDoesNotDecideThePhonePage() {
        val server = UtubotApi.parseBaseUrl("https://u.example.com/utubot")!!
        assertTrue(isPhonePage("https://u.example.com/utubot/phone/?theme=dark", server))
        assertTrue(isPhonePage("https://u.example.com/utubot/phone/?theme=dark&from=qr", server))
    }

    @Test
    fun aSignInPageIsNotThePhonePage() {
        val plain = UtubotApi.parseBaseUrl("https://u.example.com")!!
        val prefixed = UtubotApi.parseBaseUrl("https://u.example.com/utubot")!!
        assertFalse(isPhonePage("https://u.example.com/", plain))
        assertFalse(isPhonePage("https://u.example.com/web-login/wtl_abc", plain))
        assertFalse(isPhonePage("https://u.example.com/utubot/", prefixed))
        assertFalse(isPhonePage(null, plain))
        assertFalse(isPhonePage("not a url", plain))
    }
}

@OptIn(ExperimentalCoroutinesApi::class)
class BridgeTest {
    private val server = UtubotApi.parseBaseUrl("https://u.example.com")!!

    @Test
    fun originCheckMatchesSchemeHostAndPortOnly() {
        assertTrue(sameOrigin("https://u.example.com/phone/", server))
        assertTrue(sameOrigin("https://u.example.com:443/x#/y", server))
        assertFalse(sameOrigin("http://u.example.com/phone/", server))
        assertFalse(sameOrigin("https://evil.example.com/phone/", server))
        assertFalse(sameOrigin("https://u.example.com.evil.com/", server))
        assertFalse(sameOrigin("https://u.example.com:8443/", server))
        assertFalse(sameOrigin("javascript:alert(1)", server))
        assertFalse(sameOrigin(null, server))
    }

    private fun bridge(trusted: Boolean, speaker: RecordingSpeaker, scope: kotlinx.coroutines.CoroutineScope, started: MutableList<Int>, canSpeak: Boolean = true) =
        NativeBridge({ trusted }, speaker, scope, { canSpeak }, { started += 1 }, { VoiceState.Recording })

    @Test
    fun trustedPageControlsSpeechAndVoice() = runTest {
        val speaker = RecordingSpeaker()
        val started = mutableListOf<Int>()
        val b = bridge(true, speaker, this, started)
        b.speak("hello")
        advanceUntilIdle()
        b.stopSpeaking()
        b.startVoice()
        assertEquals(listOf("hello"), speaker.spoken)
        assertEquals(1, speaker.stops)
        assertEquals(1, started.size)
        assertEquals("recording", b.voiceState())
    }

    @Test
    fun pagePlaybackAndNativeSpeechTellTheGateAndForeignPagesCannot() = runTest {
        val told = mutableListOf<Boolean>()
        val gate = PlaybackGate { told += it }
        val cancels = mutableListOf<Int>()
        val speaker = RecordingSpeaker()
        val b = NativeBridge({ true }, speaker, this, { true }, {}, { VoiceState.Idle }, gate, onCancelVoice = { cancels += 1 })
        b.playbackStarted()
        b.playbackEnded()
        b.speak("hello")
        b.stopSpeaking()
        advanceUntilIdle()
        b.cancelVoice()
        assertEquals(listOf(true, false, true, false), told)
        assertEquals(1, cancels.size)

        val foreign = mutableListOf<Boolean>()
        val g2 = PlaybackGate { foreign += it }
        val f = NativeBridge({ false }, speaker, this, { true }, {}, { VoiceState.Idle }, g2, onCancelVoice = { cancels += 1 })
        f.playbackStarted()
        f.cancelVoice()
        assertTrue(foreign.isEmpty())
        assertEquals(1, cancels.size)
    }

    @Test
    fun theBridgeTellsTheActivePhraseAndTheSpokenTextOnlyToTheServerPage() = runTest {
        val spoke = mutableListOf<String>()
        val trusted = NativeBridge({ true }, RecordingSpeaker(), this, { true }, {}, { VoiceState.Idle }, PlaybackGate { }, { "hey jarvis" }, { spoke += it })
        assertEquals("hey jarvis", trusted.wakePhrase())
        trusted.spoke("the page said this")
        trusted.speak("and the phone said this")
        advanceUntilIdle()
        assertEquals(listOf("the page said this", "and the phone said this"), spoke)
        val foreign = NativeBridge({ false }, RecordingSpeaker(), this, { true }, {}, { VoiceState.Idle }, PlaybackGate { }, { "hey jarvis" }, { spoke += it })
        assertEquals("", foreign.wakePhrase())
        foreign.spoke("nope")
        assertEquals(2, spoke.size)
    }

    @Test
    fun theBridgeTellsTheWakeModeOnlyToTheServerPage() = runTest {
        val on = NativeBridge({ true }, RecordingSpeaker(), this, { true }, {}, { VoiceState.Idle }, PlaybackGate { }, { "hey jarvis" }, mode = { WakeMode.On })
        assertEquals("on", on.wakeMode())
        val paused = NativeBridge({ true }, RecordingSpeaker(), this, { true }, {}, { VoiceState.Idle }, PlaybackGate { }, { "hey jarvis" }, mode = { WakeMode.PausedUntil(1_700_000_000_000L) })
        assertEquals("paused:1700000000000", paused.wakeMode())
        val off = NativeBridge({ true }, RecordingSpeaker(), this, { true }, {}, { VoiceState.Idle }, PlaybackGate { }, { "hey jarvis" }, mode = { WakeMode.Off })
        assertEquals("off", off.wakeMode())
        val foreign = NativeBridge({ false }, RecordingSpeaker(), this, { true }, {}, { VoiceState.Idle }, PlaybackGate { }, { "hey jarvis" }, mode = { WakeMode.On })
        assertEquals("", foreign.wakeMode())
    }

    @Test
    fun duckScriptIsFeatureDetected() {
        val sent = mutableListOf<String>()
        PagePort { sent += it }.duck(true)
        assertEquals("window.utubotPhone && window.utubotPhone.setDuck && window.utubotPhone.setDuck(true)", sent.single())
    }

    @Test
    fun standScriptIsFeatureDetected() {
        assertEquals("window.utubotPhone && window.utubotPhone.setStand && window.utubotPhone.setStand(true)", standScript(true))
        assertEquals("window.utubotPhone && window.utubotPhone.setStand && window.utubotPhone.setStand(false)", standScript(false))
    }

    @Test
    fun foreignPageGetsNothing() = runTest {
        val speaker = RecordingSpeaker()
        val started = mutableListOf<Int>()
        val b = bridge(false, speaker, this, started)
        b.speak("hello")
        advanceUntilIdle()
        b.stopSpeaking()
        b.startVoice()
        assertTrue(speaker.spoken.isEmpty())
        assertEquals(0, speaker.stops)
        assertTrue(started.isEmpty())
        assertEquals("", b.voiceState())
    }

    @Test
    fun speakingIsSilentWhenReadAloudIsOff() = runTest {
        val speaker = RecordingSpeaker()
        bridge(true, speaker, this, mutableListOf(), canSpeak = false).speak("hello")
        advanceUntilIdle()
        assertTrue(speaker.spoken.isEmpty())
    }

    @Test
    fun standExitCallsTheCallbackOnlyFromTheServerOrigin() = runTest {
        val exits = mutableListOf<Int>()
        val trusted = NativeBridge({ true }, RecordingSpeaker(), this, { true }, {}, { VoiceState.Idle }, PlaybackGate { }, { "" }, {}, {}, { exits += 1 })
        trusted.standExit()
        assertEquals(1, exits.size)
        val foreign = NativeBridge({ false }, RecordingSpeaker(), this, { true }, {}, { VoiceState.Idle }, PlaybackGate { }, { "" }, {}, {}, { exits += 1 })
        foreign.standExit()
        assertEquals(1, exits.size)
    }
}

class PageHandOffTest {
    @Test
    fun jsStringEscapesQuotesNewlinesAndScriptBreakers() {
        assertEquals("\"say \\\"hi\\\"\"", jsString("say \"hi\""))
        assertEquals("\"a\\nb\"", jsString("a\nb"))
        assertEquals("\"back\\\\slash\"", jsString("back\\slash"))
        assertEquals("\"x\\u2028y\\u2029z\"", jsString("x y z"))
        assertEquals("\"it's </script>\"", jsString("it's </script>").replace("<\\/", "</"))
    }

    @Test
    fun injectedQuestionCannotBreakOutOfTheString() {
        val evil = "\"); alert(1); (\""
        assertEquals("window.utubotPhone && window.utubotPhone.ask(\"\\\"); alert(1); (\\\"\", \"auto\")", askScript(evil))
    }

    @Test
    fun stopPlaybackAsksThePageToStop() {
        val scripts = mutableListOf<String>()
        PagePort { scripts += it }.stopPlayback()
        assertEquals(listOf("window.utubotPhone && window.utubotPhone.stopPlayback && window.utubotPhone.stopPlayback()"), scripts)
    }

    @Test
    fun sendAfterReachesThePageAsSeconds() {
        val scripts = mutableListOf<String>()
        PagePort { scripts += it }.sendAfter(3)
        assertEquals(listOf("window.utubotPhone && window.utubotPhone.setSendAfter && window.utubotPhone.setSendAfter(3)"), scripts)
    }

    @Test
    fun levelReachesThePageOnlyWhenItChanges() {
        val scripts = mutableListOf<String>()
        val port = PagePort { scripts += it }
        port.level(4, 1)
        port.level(4, 1)
        port.level(8, 1)
        assertEquals(
            listOf(
                "window.utubotPhone && window.utubotPhone.setVoiceLevel && window.utubotPhone.setVoiceLevel(0.5, 1)",
                "window.utubotPhone && window.utubotPhone.setVoiceLevel && window.utubotPhone.setVoiceLevel(1.0, 1)",
            ),
            scripts,
        )
    }

    @Test
    fun theHeardLanguageRidesWithTheQuestionToThePage() {
        val scripts = mutableListOf<String>()
        val port = PagePort { scripts += it }
        port.transcript("  Bu köprü neden önemli?  ", "tr")
        port.transcript("who is this", null)
        port.transcript("who is this", "   ")
        assertEquals(
            listOf(
                "window.utubotPhone && window.utubotPhone.ask(\"Bu köprü neden önemli?\", \"auto\", {\"language\":\"tr\"})",
                "window.utubotPhone && window.utubotPhone.ask(\"who is this\", \"auto\")",
                "window.utubotPhone && window.utubotPhone.ask(\"who is this\", \"auto\")",
            ),
            scripts,
        )
    }

    @Test
    fun aHeardLanguageIsPastedAsAJsonStringAndCannotBreakOutOfTheScript() {
        val evil = "\"); alert(1); (\""
        assertEquals(
            "window.utubotPhone && window.utubotPhone.ask(\"who?\", \"auto\", {\"language\":" + jsString(evil) + "})",
            askScript("who?", "auto", evil),
        )
    }

    @Test
    fun theOnsetRidesWithTheQuestionToThePage() {
        val scripts = mutableListOf<String>()
        val port = PagePort { scripts += it }
        port.transcript("hi", Onset(2_400L, "wake"))
        assertEquals(
            listOf("window.utubotPhone && window.utubotPhone.ask(\"hi\", \"auto\", {\"onset_ago_ms\":2400,\"source\":\"wake\"})"),
            scripts,
        )
        assertEquals(
            "window.utubotPhone && window.utubotPhone.ask(\"hi\", \"auto\", {\"onset_ago_ms\":2400,\"source\":\"wake\"})",
            askScript("hi", "auto", Onset(2_400L, "wake")),
        )
    }

    @Test
    fun standReachesThePageOnlyWhenItChangesAndAgainAfterResend() {
        val scripts = mutableListOf<String>()
        val port = PagePort { scripts += it }
        port.stand(true)
        port.stand(true)
        port.stand(false)
        port.resend()
        port.stand(false)
        assertEquals(
            listOf(
                "window.utubotPhone && window.utubotPhone.setStand && window.utubotPhone.setStand(true)",
                "window.utubotPhone && window.utubotPhone.setStand && window.utubotPhone.setStand(false)",
                "window.utubotPhone && window.utubotPhone.setStand && window.utubotPhone.setStand(false)",
            ),
            scripts,
        )
    }

    @Test
    fun transcriptsAndStatesReachThePage() {
        val scripts = mutableListOf<String>()
        val port = PagePort { scripts += it }
        port.transcript("  who is this  ")
        port.transcript("   ")
        port.voiceState(VoiceState.Recording)
        port.voiceState(VoiceState.Recording)
        port.voiceState(VoiceState.Listening)
        port.resend()
        port.voiceState(VoiceState.Listening)
        assertEquals(
            listOf(
                "window.utubotPhone && window.utubotPhone.ask(\"who is this\", \"auto\")",
                "window.utubotPhone && window.utubotPhone.setVoiceState(\"recording\")",
                "window.utubotPhone && window.utubotPhone.setVoiceState(\"listening\")",
                "window.utubotPhone && window.utubotPhone.setVoiceState(\"listening\")",
            ),
            scripts,
        )
    }
}
