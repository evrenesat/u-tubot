package dev.utubot.phone.shell

import dev.utubot.phone.state.backoffMs
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class ShellRecoveryTest {
    @Test
    fun errorThenErrorAgainWaitsLongerThenNetworkBackRetriesNowAndLoadedResets() {
        val first = recover(RecoveryState(), RecoveryEvent.LoadError)
        assertEquals(RecoveryState(failures = 1, failed = true), first.first)
        assertEquals(RecoveryAction.RetryAfter(backoffMs(1)), first.second)

        val second = recover(first.first, RecoveryEvent.LoadError)
        assertEquals(RecoveryState(failures = 2, failed = true), second.first)
        assertEquals(RecoveryAction.RetryAfter(backoffMs(2)), second.second)
        assertTrue(backoffMs(2) > backoffMs(1))

        val back = recover(second.first, RecoveryEvent.NetworkBack)
        assertEquals(second.first, back.first)
        assertEquals(RecoveryAction.RetryNow, back.second)

        val loaded = recover(second.first, RecoveryEvent.Loaded)
        assertEquals(RecoveryState(), loaded.first)
        assertEquals(RecoveryAction.None, loaded.second)
    }

    @Test
    fun rendererGoneSixTimesRecreatesFiveThenGivesUp() {
        var state = RecoveryState()
        repeat(RENDERER_RETRY_LIMIT) {
            val (next, action) = recover(state, RecoveryEvent.RendererGone)
            state = next
            assertEquals(RecoveryAction.Recreate, action)
        }
        assertEquals(RENDERER_RETRY_LIMIT, state.failures)

        val (last, action) = recover(state, RecoveryEvent.RendererGone)
        assertEquals(RENDERER_RETRY_LIMIT + 1, last.failures)
        assertEquals(RecoveryAction.GiveUp, action)
    }

    @Test
    fun signInFailureIsALoadErrorSoTheNetworkComingBackRetriesIt() {
        val (failed, action) = recover(RecoveryState(), RecoveryEvent.LoadError)
        assertEquals(RecoveryState(failures = 1, failed = true), failed)
        assertEquals(RecoveryAction.RetryAfter(backoffMs(1)), action)
        assertEquals(RecoveryAction.RetryNow, recover(failed, RecoveryEvent.NetworkBack).second)
    }

    @Test
    fun networkBackAndRetryDueWithoutAFailureGiveNone() {
        val state = RecoveryState()
        assertEquals(state, recover(state, RecoveryEvent.NetworkBack).first)
        assertEquals(RecoveryAction.None, recover(state, RecoveryEvent.NetworkBack).second)
        assertEquals(state, recover(state, RecoveryEvent.RetryDue).first)
        assertEquals(RecoveryAction.None, recover(state, RecoveryEvent.RetryDue).second)
    }
}