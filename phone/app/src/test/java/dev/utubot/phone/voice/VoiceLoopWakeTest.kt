package dev.utubot.phone.voice

import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import kotlin.concurrent.thread

private const val SECOND_SAMPLES = 16_000

/** The voice loop around the real detector and models, on the committed "hey jarvis" clip. */
@OptIn(ExperimentalCoroutinesApi::class)
class VoiceLoopWakeTest {
    private val phrase = WakeWordFixtures.paddedSamples("hey_jarvis.wav", padSeconds = 0)

    private fun feed(loop: VoiceLoop, samples: ShortArray) {
        var at = 0
        while (at < samples.size) {
            val n = minOf(CAPTURE_SAMPLES, samples.size - at)
            loop.onFrame(samples.copyOfRange(at, at + n).let { if (it.size == CAPTURE_SAMPLES) it else it.copyOf(CAPTURE_SAMPLES) })
            at += n
        }
    }

    private fun silence(seconds: Double) = ShortArray((seconds * SECOND_SAMPLES).toInt())

    @Test
    fun aFollowUpHeyJarvisRightAfterAnAnswerWakesThePhone() = runTest {
        val detector = WakeWordFixtures.detector()
        val loop = VoiceLoop(this, FakeApi(), detector, FakeSpeaker(), FakeCue(), { 15 }, "en", {}, { error(it) })
        loop.start()
        feed(loop, silence(3.0))
        assertEquals(VoiceState.Listening, loop.state.value.state)
        loop.playbackStarted()
        feed(loop, silence(1.5))
        loop.playbackEnded()
        feed(loop, silence(PLAYBACK_HOLD_OFF_MS / 1000.0))
        testScheduler.advanceTimeBy(PLAYBACK_HOLD_OFF_MS + 1)
        testScheduler.runCurrent()
        assertEquals(VoiceState.Listening, loop.state.value.state)
        feed(loop, silence(0.2))
        feed(loop, phrase)
        feed(loop, silence(0.5))
        assertEquals("the phrase 0.6 s after the answer ended woke it", VoiceState.Recording, loop.state.value.state)
        loop.stop()
        detector.close()
    }

    @Test
    fun heyJarvisEarlyInAPlaybackBargesIn() = runTest {
        val detector = WakeWordFixtures.detector()
        var stopAsked = 0
        val loop = VoiceLoop(this, FakeApi(), detector, FakeSpeaker(), FakeCue(), { 15 }, "en", {}, { error(it) }, { stopAsked++ })
        loop.start()
        feed(loop, silence(3.0))
        loop.playbackStarted()
        feed(loop, silence(0.2))
        feed(loop, phrase)
        feed(loop, silence(0.5))
        assertEquals("the page was asked to stop", 1, stopAsked)
        assertEquals(1, loop.stats.drain().bargeInTriggers)
        loop.playbackEnded()
        assertEquals(VoiceState.Recording, loop.state.value.state)
        loop.stop()
        detector.close()
    }

    @Test
    fun aWakeWordWithNoPageToAnswerRecordsNothing() = runTest {
        val detector = WakeWordFixtures.detector()
        val api = FakeApi()
        val cue = FakeCue()
        val loop = VoiceLoop(this, api, detector, FakeSpeaker(), cue, { 15 }, "en", {}, { error(it) }, canAnswer = { false })
        loop.start()
        feed(loop, silence(3.0))
        feed(loop, silence(0.2))
        feed(loop, phrase)
        feed(loop, silence(0.5))
        assertEquals(VoiceState.Listening, loop.state.value.state)
        assertEquals("no beep with no page", 0, cue.heard)
        assertEquals("nothing uploaded with no page", 0, api.speechCalls)
        loop.stop()
        detector.close()
    }

    @Test
    fun theSameWakeWordRecordsWhenAPageCanAnswer() = runTest {
        val detector = WakeWordFixtures.detector()
        val api = FakeApi()
        val cue = FakeCue()
        val loop = VoiceLoop(this, api, detector, FakeSpeaker(), cue, { 15 }, "en", {}, { error(it) }, canAnswer = { true })
        loop.start()
        feed(loop, silence(3.0))
        feed(loop, silence(0.2))
        feed(loop, phrase)
        feed(loop, silence(0.5))
        assertEquals(VoiceState.Recording, loop.state.value.state)
        assertEquals(1, cue.heard)
        loop.stop()
        detector.close()
    }

    @Test
    fun theGateAndTheLoopNeverWaitForEachOther() {
        lateinit var loop: VoiceLoop
        val gate = PlaybackGate { playing -> if (playing) loop.playbackStarted() else loop.playbackEnded() }
        val scope = kotlinx.coroutines.CoroutineScope(kotlinx.coroutines.Dispatchers.Default)
        loop = VoiceLoop(scope, FakeApi(), FakeWake(), FakeSpeaker(), FakeCue(), { 15 }, "en", {}, {}, { }, { gate.reset() })
        loop.start()
        val done = CountDownLatch(2)
        val stop = java.util.concurrent.atomic.AtomicBoolean(false)
        val hammer = thread {
            var i = 0
            while (!stop.get()) {
                gate.start("s${i % 3}")
                gate.end("s${i % 3}")
                i++
            }
            done.countDown()
        }
        val driver = thread {
            repeat(3) {
                gate.start("page")
                loop.tap()
                Thread.sleep(STOP_WAIT_MS + 200)
                loop.cancelPrompt()
            }
            stop.set(true)
            done.countDown()
        }
        val finished = done.await(60, TimeUnit.SECONDS)
        if (!finished) {
            hammer.interrupt()
            driver.interrupt()
        }
        loop.stop()
        scope.coroutineContext[kotlinx.coroutines.Job]?.cancel()
        assertTrue("the gate and the loop deadlocked", finished)
    }
}
