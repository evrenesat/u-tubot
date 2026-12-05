package dev.utubot.phone.voice

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class MicPausePolicyTest {
    private val own = setOf(7)
    private val foreign = listOf(42)

    @Test
    fun ownRecordingIsIgnored() {
        val policy = MicPausePolicy(enabled = true)
        var t = 0L
        repeat(40) {
            assertEquals(MicPauseAction.None, policy.evaluate(listOf(7), own, t).action)
            t += 500
        }
        assertFalse(policy.paused)
    }

    @Test
    fun aForeignRecordingPausesOnceAfterTheDebounce() {
        val policy = MicPausePolicy(enabled = true)
        assertEquals(MicPauseAction.None, policy.evaluate(foreign, own, 0).action)
        assertEquals(MicPauseAction.None, policy.evaluate(foreign, own, 1_999).action)
        assertEquals(MicPauseAction.Pause, policy.evaluate(foreign, own, 2_000).action)
        assertTrue(policy.paused)
        assertEquals(MicPauseAction.None, policy.evaluate(foreign, own, 2_500).action)
        assertEquals(MicPauseAction.None, policy.evaluate(foreign, own, 30_000).action)
    }

    @Test
    fun theResumeHappensOnceWhenTheForeignRecordingEnds() {
        val policy = MicPausePolicy(enabled = true)
        policy.evaluate(foreign, own, 0)
        policy.evaluate(foreign, own, 2_000)
        assertEquals(MicPauseAction.None, policy.evaluate(emptyList(), own, 12_000).action)
        assertEquals(MicPauseAction.None, policy.evaluate(emptyList(), own, 13_000).action)
        assertEquals(MicPauseAction.Resume, policy.evaluate(emptyList(), own, 14_000).action)
        assertFalse(policy.paused)
        assertEquals(MicPauseAction.None, policy.evaluate(emptyList(), own, 40_000).action)
    }

    @Test
    fun ownRecordingNextToAForeignOneIsStillAPause() {
        val policy = MicPausePolicy(enabled = true)
        assertEquals(MicPauseAction.None, policy.evaluate(listOf(7, 42), own, 0).action)
        assertEquals(MicPauseAction.Pause, policy.evaluate(listOf(7, 42), own, 2_000).action)
    }

    @Test
    fun flappingInputProducesAtMostOneTransitionPerTenSeconds() {
        val policy = MicPausePolicy(enabled = true)
        val transitions = mutableListOf<Pair<Long, MicPauseAction>>()
        var t = 0L
        while (t <= 60_000) {
            val busy = (t / 2_500) % 2 == 0L
            val decision = policy.evaluate(if (busy) foreign else emptyList(), own, t)
            if (decision.action != MicPauseAction.None) transitions += t to decision.action
            t += 500
        }
        assertTrue("some transitions", transitions.isNotEmpty())
        transitions.zipWithNext().forEach { (a, b) ->
            assertTrue("gap between ${a.first} and ${b.first}", b.first - a.first >= MIC_TRANSITION_GAP_MS)
        }
        assertTrue("at most one per 10 s over a minute", transitions.size <= 6)
    }

    @Test
    fun aDueResumeInsideTheGapIsReportedOnceAsSuppressed() {
        val policy = MicPausePolicy(enabled = true)
        policy.evaluate(foreign, own, 0)
        assertEquals(MicPauseAction.Pause, policy.evaluate(foreign, own, 2_000).action)
        policy.evaluate(emptyList(), own, 3_000)
        val held = policy.evaluate(emptyList(), own, 5_000)
        assertEquals(MicPauseAction.None, held.action)
        assertTrue(held.suppressed)
        val again = policy.evaluate(emptyList(), own, 5_250)
        assertEquals(MicPauseAction.None, again.action)
        assertFalse("reported once", again.suppressed)
        assertEquals(MicPauseAction.Resume, policy.evaluate(emptyList(), own, 12_000).action)
    }

    @Test
    fun aSettingOffProducesNothing() {
        val policy = MicPausePolicy(enabled = false)
        var t = 0L
        repeat(60) {
            assertEquals(MicPauseAction.None, policy.evaluate(foreign, own, t).action)
            t += 1_000
        }
        assertFalse(policy.paused)
        assertFalse(policy.pending)
    }
}

class GuardedRegistrationTest {
    @Test
    fun aRefusedRegisterIsLoggedAndNotRemovedLater() {
        val logged = mutableListOf<String>()
        var removed = 0
        val registration = GuardedRegistration(
            register = { throw IllegalArgumentException("refused") },
            unregister = { removed++ },
            log = { logged += it },
        )
        assertFalse(registration.start())
        registration.stop()
        assertEquals(0, removed)
        assertEquals(1, logged.size)
    }

    @Test
    fun aRefusedUnregisterIsLoggedAndNeverThrown() {
        val logged = mutableListOf<String>()
        val registration = GuardedRegistration(
            register = { },
            unregister = { throw IllegalArgumentException("Receiver not registered: null") },
            log = { logged += it },
        )
        assertTrue(registration.start())
        registration.stop()
        registration.stop()
        assertEquals(1, logged.size)
        assertEquals("Registration not removed: IllegalArgumentException", logged.single())
    }

    @Test
    fun aStopWithoutAStartDoesNothing() {
        var removed = 0
        GuardedRegistration(register = { }, unregister = { removed++ }).stop()
        assertEquals(0, removed)
    }
}

class PauseLedgerTest {
    @Test
    fun countsOnlyPausesInTheWindow() {
        var now = 0L
        val ledger = PauseLedger { now }
        ledger.record()
        now = 30_000
        ledger.record()
        now = 70_000
        assertEquals(1, ledger.countSince(60_000))
        assertEquals(0, PauseLedger { 0L }.countSince(60_000))
    }
}
