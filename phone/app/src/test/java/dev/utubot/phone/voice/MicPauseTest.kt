package dev.utubot.phone.voice

import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.IOException

private class FakeCapture(private var failures: Int = 0) : PausableCapture {
    val times = mutableListOf<Long>()
    var pauses = 0
    var open = true
    var clock: () -> Long = { 0L }

    override fun pause() {
        pauses++
        open = false
    }

    override fun resume() {
        times += clock()
        if (failures > 0) {
            failures--
            throw IOException("Microphone busy")
        }
        open = true
    }
}

@OptIn(ExperimentalCoroutinesApi::class)
class MicPauseTest {
    @Test
    fun retryWaitsTwoSecondsThenDoublesUpToThirtySeconds() {
        assertEquals(2_000L, retryDelayMs(0))
        assertEquals(4_000L, retryDelayMs(1))
        assertEquals(16_000L, retryDelayMs(3))
        assertEquals(30_000L, retryDelayMs(4))
        assertEquals(30_000L, retryDelayMs(40))
        assertEquals(OTHER_APP_DEBOUNCE_MS, 2_000L)
    }

    @Test
    fun aBusyMicrophoneIsRetriedWithBackOffUntilItOpens() = runTest {
        val capture = FakeCapture(failures = 4)
        capture.clock = { testScheduler.currentTime }
        val paused = MutableStateFlow(false)
        val told = mutableListOf<Boolean>()
        val control = MicPauseControl(this, capture, paused) { told += it }
        control.start()
        paused.value = true
        advanceUntilIdle()
        assertEquals(1, capture.pauses)
        assertEquals(listOf(true), told)
        paused.value = false
        advanceUntilIdle()
        assertEquals(listOf(0L, 2_000L, 6_000L, 14_000L, 30_000L), capture.times)
        assertTrue(capture.open)
        assertEquals(listOf(true, false), told)
        control.stop()
    }

    @Test
    fun aStartWithoutAPauseNeverReopensTheMicrophone() = runTest {
        val capture = FakeCapture()
        capture.clock = { testScheduler.currentTime }
        val paused = MutableStateFlow(false)
        val told = mutableListOf<Boolean>()
        val control = MicPauseControl(this, capture, paused) { told += it }
        control.start()
        control.start()
        advanceUntilIdle()
        testScheduler.advanceTimeBy(60_000)
        testScheduler.runCurrent()
        assertEquals("no resume without an earlier pause", 0, capture.times.size)
        assertEquals(0, capture.pauses)
        assertTrue(told.isEmpty())
        control.stop()
    }

    @Test
    fun aRepeatedPauseIsReleasedOnceAndNeverReopenedInANormalRun() = runTest {
        val capture = FakeCapture()
        capture.clock = { testScheduler.currentTime }
        val paused = MutableStateFlow(false)
        val control = MicPauseControl(this, capture, paused) { }
        control.start()
        paused.value = true
        advanceUntilIdle()
        paused.value = false
        advanceUntilIdle()
        testScheduler.advanceTimeBy(30_000)
        testScheduler.runCurrent()
        assertEquals("one release, no reopen loop within 30 s", 1, capture.times.size)
        assertEquals(1, capture.pauses)
        control.stop()
    }

    @Test
    fun aFailedReopenAfterAPauseTellsTheCallerOnce() = runTest {
        val capture = FakeCapture(failures = 3)
        capture.clock = { testScheduler.currentTime }
        val paused = MutableStateFlow(false)
        var failed = 0
        val control = MicPauseControl(this, capture, paused) { }
        control.onResumeFailed = { failed++ }
        control.start()
        paused.value = true
        advanceUntilIdle()
        paused.value = false
        advanceUntilIdle()
        testScheduler.advanceTimeBy(60_000)
        testScheduler.runCurrent()
        assertEquals("one report for the first failed reopen", 1, failed)
        assertEquals(4, capture.times.size)
        control.stop()
    }

    @Test
    fun pausingAgainDuringRetriesStopsThemAndAResumeStartsOver() = runTest {
        val capture = FakeCapture(failures = 100)
        capture.clock = { testScheduler.currentTime }
        val paused = MutableStateFlow(false)
        val control = MicPauseControl(this, capture, paused) { }
        control.start()
        paused.value = true
        advanceUntilIdle()
        paused.value = false
        testScheduler.advanceTimeBy(2_500)
        testScheduler.runCurrent()
        paused.value = true
        advanceUntilIdle()
        val before = capture.times.size
        testScheduler.advanceTimeBy(60_000)
        testScheduler.runCurrent()
        assertEquals("no retry while paused", before, capture.times.size)
        assertEquals(2, capture.pauses)
        control.stop()
    }

    @Test
    fun theLoopRestsInIdleWhilePausedAndListensAgainOnResume() = runTest {
        val wake = FakeWake()
        val loop = VoiceLoop(this, FakeApi(), wake, FakeSpeaker(), FakeCue(), { 15 }, "en", {}, { error(it) })
        loop.start()
        assertEquals(VoiceState.Listening, loop.state.value.state)
        loop.tap()
        assertEquals(VoiceState.Recording, loop.state.value.state)
        loop.pause()
        assertEquals(VoiceState.Idle, loop.state.value.state)
        loop.resume()
        assertEquals(VoiceState.Listening, loop.state.value.state)
        loop.stop()
    }

    @Test
    fun theLoopWithoutAWakeWordRestsInIdleAfterAResume() = runTest {
        val loop = VoiceLoop(this, FakeApi(), null, FakeSpeaker(), FakeCue(), { 15 }, "en", {}, { error(it) })
        loop.start()
        loop.pause()
        loop.resume()
        assertEquals(VoiceState.Idle, loop.state.value.state)
        loop.stop()
    }

    @Test
    fun aPauseHeldByAnyReasonKeepsTheMicrophoneReleased() {
        VoiceHub.setReleaseEnabled(true)
        assertFalse(VoiceHub.paused.value)
        VoiceHub.pause(PAUSE_REASON_PAGE)
        VoiceHub.pause(PAUSE_REASON_OTHER_APP)
        assertTrue(VoiceHub.paused.value)
        VoiceHub.resume(PAUSE_REASON_PAGE)
        assertTrue("another app still records", VoiceHub.paused.value)
        VoiceHub.resume(PAUSE_REASON_OTHER_APP)
        assertFalse(VoiceHub.paused.value)
        VoiceHub.resume(PAUSE_REASON_OTHER_APP)
        assertFalse(VoiceHub.paused.value)
        VoiceHub.setReleaseEnabled(false)
    }

    @Test
    fun aPauseWhileTheSettingIsOffIsIgnored() {
        VoiceHub.setReleaseEnabled(false)
        VoiceHub.pause(PAUSE_REASON_PAGE)
        assertFalse(VoiceHub.paused.value)
    }

    @Test
    fun turningTheSettingOffDropsAHeldPause() {
        VoiceHub.setReleaseEnabled(true)
        VoiceHub.pause(PAUSE_REASON_PAGE)
        assertTrue(VoiceHub.paused.value)
        VoiceHub.setReleaseEnabled(false)
        assertFalse(VoiceHub.paused.value)
    }

    @Test
    fun theReleaseCanBeSwitchedOnAndOff() {
        VoiceHub.setReleaseEnabled(true)
        assertTrue(VoiceHub.releaseEnabled)
        VoiceHub.setReleaseEnabled(false)
        assertFalse(VoiceHub.releaseEnabled)
        VoiceHub.setReleaseEnabled(true)
    }

    @Test
    fun theOwnersPauseHoldsWhileTheSettingIsOff() {
        VoiceHub.setReleaseEnabled(false)
        VoiceHub.pause(PAUSE_REASON_USER)
        assertTrue(VoiceHub.paused.value)
        VoiceHub.resume(PAUSE_REASON_USER)
        assertFalse(VoiceHub.paused.value)
        VoiceHub.setReleaseEnabled(true)
    }

    @Test
    fun aSilencedMicrophoneIsPausedAndShownAsSilent() {
        VoiceHub.setReleaseEnabled(true)
        VoiceHub.listenChanged(ListenState.Listening, "test")
        VoiceHub.pause(PAUSE_REASON_SILENT)
        VoiceHub.silentChanged(true, "silent")
        assertEquals(MicStatus.Silent, VoiceHub.mic.value)
        VoiceHub.resume(PAUSE_REASON_SILENT)
        VoiceHub.silentChanged(false, "retry ok")
        assertEquals(MicStatus.Listening, VoiceHub.mic.value)
        VoiceHub.listenChanged(ListenState.Stopped, "shutdown")
    }

    @Test
    fun aServiceStopDropsItsOwnPausesOnly() {
        VoiceHub.setReleaseEnabled(true)
        VoiceHub.pause(PAUSE_REASON_PAGE)
        VoiceHub.pause(PAUSE_REASON_USER)
        VoiceHub.pause(PAUSE_REASON_COURTESY)
        VoiceHub.clearServicePauses()
        assertTrue("the page's pause is not the service's", VoiceHub.paused.value)
        assertFalse(VoiceHub.isPaused(PAUSE_REASON_USER))
        VoiceHub.resume(PAUSE_REASON_PAGE)
        assertFalse(VoiceHub.paused.value)
    }
}
