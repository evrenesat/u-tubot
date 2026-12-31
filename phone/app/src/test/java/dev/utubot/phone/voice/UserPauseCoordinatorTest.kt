package dev.utubot.phone.voice

import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.TestScope
import kotlinx.coroutines.test.advanceTimeBy
import kotlinx.coroutines.test.runCurrent
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

@OptIn(ExperimentalCoroutinesApi::class)
class UserPauseCoordinatorTest {
    private fun TestScope.coordinator(
        stored: () -> Long,
        save: (Long) -> Unit,
        paused: () -> Unit,
        resumed: () -> Unit,
        baseNow: Long = 1_000L,
    ) = UserPauseCoordinator(
        scope = backgroundScope,
        clock = { baseNow + testScheduler.currentTime },
        readStored = { stored() },
        saveStored = { save(it) },
        onPause = paused,
        onResume = resumed,
    )

    @Test
    fun wakeOffWinsOverAFutureStoredPause() {
        assertEquals(StoredPauseAction.Ignore, storedPauseAction(false, 2_000L, 1_000L))
        assertEquals(StoredPauseAction.ClearExpired, storedPauseAction(false, 900L, 1_000L))
        assertEquals(StoredPauseAction.Ignore, storedPauseAction(false, 0L, 1_000L))
        assertEquals(StoredPauseAction.Hold, storedPauseAction(true, 2_000L, 1_000L))
        assertEquals(StoredPauseAction.ClearExpired, storedPauseAction(true, 900L, 1_000L))
        assertEquals(StoredPauseAction.Ignore, storedPauseAction(true, 0L, 1_000L))
    }

    @Test
    fun resumeNowClearsTheStoredEndWhenTheServiceIsStopped() {
        assertEquals(ResumeNowRoute.ClearStored, resumeNowRoute(false))
        assertEquals(ResumeNowRoute.SendToService, resumeNowRoute(true))
    }

    @Test
    fun aFutureStoredPauseIsRestoredOnStartAndEndsByItself() = runTest {
        var stored = 2_000L
        var paused = false
        var resumes = 0
        val c = coordinator({ stored }, { stored = it }, { paused = true }, { paused = false; resumes++ })
        c.checkStored()
        runCurrent()
        assertEquals("a future stored pause is not cleared at a service command", 2_000L, stored)
        assertFalse(paused)
        c.hold(stored)
        runCurrent()
        assertTrue(paused)
        assertEquals(2_000L, stored)
        advanceTimeBy(1_000L)
        runCurrent()
        assertEquals(0L, stored)
        assertFalse(paused)
        assertEquals(1, resumes)
    }

    @Test
    fun anExpiredStoredPauseIsClearedAtTheNextServiceCommand() = runTest {
        var stored = 500L
        var paused = false
        var resumes = 0
        val c = coordinator({ stored }, { stored = it }, { paused = true }, { paused = false; resumes++ })
        c.checkStored()
        runCurrent()
        assertEquals(0L, stored)
        assertFalse(paused)
        assertEquals(1, resumes)
    }

    @Test
    fun resumeNowClearsAFutureStoredPauseLeftByAStoppedService() = runTest {
        var stored = 9_000L
        var paused = true
        var resumes = 0
        val c = coordinator({ stored }, { stored = it }, { paused = true }, { paused = false; resumes++ })
        c.resumeNow()
        runCurrent()
        assertEquals(0L, stored)
        assertFalse(paused)
        assertEquals(1, resumes)
    }

    @Test
    fun releaseKeepsTheStoredEndButEndsTheHeldPause() = runTest {
        var stored = 0L
        var paused = false
        val c = coordinator({ stored }, { stored = it }, { paused = true }, { paused = false })
        c.hold(2_000L)
        runCurrent()
        assertTrue(paused)
        assertEquals(2_000L, stored)
        c.releaseTimer()
        runCurrent()
        assertFalse(paused)
        assertEquals("the stored end survives the service shutting down", 2_000L, stored)
    }

    @Test
    fun aPauseSurvivesAServiceRestartAndIsRestoredOnTheNextOpen() = runTest {
        var stored = 0L
        var paused = false
        val first = coordinator({ stored }, { stored = it }, { paused = true }, { paused = false })
        first.hold(5_000L)
        runCurrent()
        first.releaseTimer()
        runCurrent()
        assertFalse(paused)
        assertEquals(5_000L, stored)

        val second = coordinator({ stored }, { stored = it }, { paused = true }, { paused = false })
        second.checkStored()
        runCurrent()
        assertEquals("a future stored pause is kept across a restart", 5_000L, stored)
        second.hold(stored)
        runCurrent()
        assertTrue(paused)
        assertEquals(5_000L, stored)
        advanceTimeBy(4_000L)
        runCurrent()
        assertEquals(0L, stored)
        assertFalse(paused)
    }

    @Test
    fun anExpiredStoredCheckQueuedBeforeANewPauseEndsOnlyTheOldOne() = runTest {
        var stored = 500L
        var paused = false
        val c = coordinator({ stored }, { stored = it }, { paused = true }, { paused = false })
        c.checkStored()
        c.hold(5_000L)
        runCurrent()
        assertEquals(5_000L, stored)
        assertTrue(paused)
        advanceTimeBy(4_000L)
        runCurrent()
        assertEquals(0L, stored)
        assertFalse(paused)
    }

    @Test
    fun aStoredCheckQueuedAfterANewPauseSeesTheNewFutureEnd() = runTest {
        var stored = 0L
        var paused = false
        val c = coordinator({ stored }, { stored = it }, { paused = true }, { paused = false })
        c.hold(5_000L)
        c.checkStored()
        runCurrent()
        assertEquals(5_000L, stored)
        assertTrue(paused)
    }

    @Test
    fun aNewPauseStartedBeforeTheOldExpiresKeepsItsOwnEnd() = runTest {
        var stored = 0L
        var paused = false
        val c = coordinator({ stored }, { stored = it }, { paused = true }, { paused = false })
        c.hold(2_000L)
        runCurrent()
        advanceTimeBy(500L)
        c.hold(3_500L)
        runCurrent()
        assertEquals(3_500L, stored)
        advanceTimeBy(500L)
        runCurrent()
        assertEquals("the old timer must not clear the new pause", 3_500L, stored)
        assertTrue(paused)
        advanceTimeBy(1_500L)
        runCurrent()
        assertEquals(0L, stored)
        assertFalse(paused)
    }

    @Test
    fun anOldExpiryQueuedBeforeANewPauseDoesNotClearTheNewOne() = runTest {
        var stored = 0L
        var paused = false
        val c = coordinator({ stored }, { stored = it }, { paused = true }, { paused = false })
        c.hold(2_000L)
        runCurrent()
        advanceTimeBy(1_000L)
        c.hold(3_000L)
        runCurrent()
        assertEquals(3_000L, stored)
        assertTrue(paused)
    }

    @Test
    fun aResumeQueuedBeforeAPauseLeavesTheNewPauseHeldAndStored() = runTest {
        var stored = 0L
        var paused = false
        val c = coordinator({ stored }, { stored = it }, { paused = true }, { paused = false })
        c.hold(2_000L)
        runCurrent()
        c.resumeNow()
        c.hold(3_000L)
        runCurrent()
        assertEquals(3_000L, stored)
        assertTrue(paused)
    }

    @Test
    fun aPauseQueuedBeforeAResumeEndsItAndLeavesNoStoredEnd() = runTest {
        var stored = 0L
        var paused = false
        val c = coordinator({ stored }, { stored = it }, { paused = true }, { paused = false })
        c.hold(2_000L)
        runCurrent()
        c.hold(3_000L)
        c.resumeNow()
        runCurrent()
        assertEquals(0L, stored)
        assertFalse(paused)
    }

    @Test
    fun aPauseSavesItsEndBeforeApplyingThePause() = runTest {
        val order = mutableListOf<String>()
        val c = coordinator({ 0L }, { order += "save:$it" }, { order += "pause" }, { order += "resume" })
        c.holdAndWait(5_000L)
        assertEquals(listOf("save:5000", "pause"), order)
    }

    @Test
    fun aBarrierWaitsForAnExpiredStoredCheckBeforeATapCanAccept() = runTest {
        var stored = 500L
        var paused = true
        val c = coordinator({ stored }, { stored = it }, { paused = true }, { paused = false })
        c.checkStored()
        val barrier = c.barrier()
        assertFalse(barrier.isCompleted)
        runCurrent()
        assertTrue(barrier.isCompleted)
        assertEquals(0L, stored)
        assertFalse(paused)
    }

    @Test
    fun aBarrierWaitsForAPauseAndResumeBeforeAnActionRuns() = runTest {
        var stored = 0L
        var paused = false
        val c = coordinator({ stored }, { stored = it }, { paused = true }, { paused = false })
        c.hold(5_000L)
        val afterPause = c.barrier()
        assertFalse(afterPause.isCompleted)
        runCurrent()
        assertTrue(afterPause.isCompleted)
        assertTrue(paused)
        assertEquals(5_000L, stored)

        c.resumeNow()
        val afterResume = c.barrier()
        assertFalse(afterResume.isCompleted)
        runCurrent()
        assertTrue(afterResume.isCompleted)
        assertFalse(paused)
        assertEquals(0L, stored)
    }
}
