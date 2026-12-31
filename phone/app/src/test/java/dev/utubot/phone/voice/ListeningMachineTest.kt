package dev.utubot.phone.voice

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class ListeningMachineTest {
    private class Fake {
        var opens = 0
        var closes = 0
        val logs = mutableListOf<String>()
        val machine = ListeningMachine(open = { _, _ -> opens++ }, close = { closes++ }, log = { logs += it })
    }

    @Test
    fun aStartFromTheLaunchTheTapAndTheResumeAtOnceOpensOneCapture() {
        val f = Fake()
        assertTrue(f.machine.requestStart("app"))
        assertFalse(f.machine.requestStart("tap"))
        assertFalse(f.machine.requestStart("resume"))
        f.machine.opened(f.machine.currentGeneration, "app")
        assertFalse(f.machine.requestStart("tap"))
        assertEquals(1, f.opens)
        assertEquals(0, f.closes)
        assertEquals(ListenState.Listening, f.machine.current)
    }

    @Test
    fun aStopClosesOnceAndAStopWhileStoppedDoesNothing() {
        val f = Fake()
        f.machine.requestStart("app")
        f.machine.opened(f.machine.currentGeneration, "app")
        assertTrue(f.machine.requestStop("shutdown"))
        assertFalse(f.machine.requestStop("shutdown"))
        assertEquals(1, f.closes)
        assertEquals(ListenState.Stopped, f.machine.current)
    }

    @Test
    fun aStartAfterAStopOpensAgain() {
        val f = Fake()
        f.machine.requestStart("app")
        f.machine.requestStop("shutdown")
        assertTrue(f.machine.requestStart("tap"))
        assertEquals(2, f.opens)
    }

    @Test
    fun aPauseAndItsReleaseEachChangeStateOnce() {
        val f = Fake()
        f.machine.requestStart("app")
        f.machine.opened(f.machine.currentGeneration, "app")
        f.machine.paused(true, "page")
        f.machine.paused(true, "page")
        assertEquals(ListenState.Paused, f.machine.current)
        f.machine.paused(false, "released")
        assertEquals(ListenState.Listening, f.machine.current)
        assertEquals(1, f.opens)
    }

    @Test
    fun aCaptureFollowsTheLoopAndEveryTransitionIsLoggedOnceWithItsReason() {
        val f = Fake()
        f.machine.requestStart("app")
        f.machine.opened(f.machine.currentGeneration, "app")
        f.machine.loop(capturing = true, reason = "recording")
        f.machine.loop(capturing = true, reason = "recording")
        f.machine.loop(capturing = false, reason = "listening")
        assertEquals(
            listOf(
                "listen: Stopped -> Starting (app)",
                "listen: Starting -> Listening (app)",
                "listen: Listening -> Capturing (recording)",
                "listen: Capturing -> Listening (listening)",
            ),
            f.logs,
        )
    }

    @Test
    fun aRefusedStartIsLoggedWithItsReason() {
        val f = Fake()
        f.machine.requestStart("app")
        f.machine.requestStart("tap")
        assertTrue(f.logs.last().contains("start (tap) ignored"))
    }

    @Test
    fun aStaleOpenIsNotCurrentAndCannotMarkTheMachineListening() {
        val f = Fake()
        f.machine.requestStart("app")
        val first = f.machine.currentGeneration
        f.machine.requestStop("reopen wake word")
        f.machine.requestStart("wake word on")
        val second = f.machine.currentGeneration
        assertFalse(f.machine.isOpening(first))
        assertTrue(f.machine.isOpening(second))
        assertFalse(f.machine.opened(first))
        assertEquals(ListenState.Starting, f.machine.current)
        assertTrue(f.machine.opened(second))
        assertEquals(ListenState.Listening, f.machine.current)
    }

    @Test
    fun aWakeRequestWhileStartingDoesNothing() {
        assertEquals(WakeOnAction.Nothing, wakeOnAction(ListenState.Starting, detectorLoaded = false, captureRunning = false))
        assertEquals(WakeOnAction.Nothing, wakeOnAction(ListenState.Starting, detectorLoaded = false, captureRunning = true))
    }

    @Test
    fun aWakeRequestReopensOnlyAListeningLoopWithoutADetector() {
        assertEquals(WakeOnAction.Reopen, wakeOnAction(ListenState.Listening, detectorLoaded = false, captureRunning = false))
        assertEquals(WakeOnAction.Defer, wakeOnAction(ListenState.Listening, detectorLoaded = false, captureRunning = true))
        assertEquals(WakeOnAction.Nothing, wakeOnAction(ListenState.Listening, detectorLoaded = true, captureRunning = false))
        assertEquals(WakeOnAction.Nothing, wakeOnAction(ListenState.Stopped, detectorLoaded = false, captureRunning = false))
    }
}
