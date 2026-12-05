package dev.utubot.phone.voice

import org.junit.Assert.assertEquals
import org.junit.Test

class VoiceIdleTest {
    private fun action(
        capturing: Boolean = false,
        wake: Boolean = true,
        stopWhenIdle: Boolean = false,
        reopen: Boolean = false,
        silenced: Boolean = false,
        otherPauses: Set<String> = emptySet(),
        tapPending: Boolean = false,
    ) = idleAction(capturing, wake, stopWhenIdle, reopen, silenced, otherPauses, tapPending)

    @Test
    fun aRunningCaptureIsNeverInterrupted() {
        assertEquals(IdleAction.Stay, action(capturing = true, wake = false, stopWhenIdle = true, otherPauses = setOf(PAUSE_REASON_USER)))
    }

    @Test
    fun aTapStartedServiceWithTheWakeWordOffShutsDownWhenTheCaptureEnds() {
        assertEquals(IdleAction.Shutdown, action(wake = false))
    }

    @Test
    fun aPauseThatDropsARecordingWithTheWakeWordOffShutsDown() {
        for (reason in listOf(PAUSE_REASON_USER, PAUSE_REASON_PAGE, PAUSE_REASON_OTHER_APP, PAUSE_REASON_COURTESY)) {
            assertEquals(reason, IdleAction.Shutdown, action(wake = false, otherPauses = setOf(reason)))
        }
    }

    @Test
    fun aSilentMicrophoneKeepsTheServiceUpEvenWithTheWakeWordOff() {
        assertEquals(IdleAction.Stay, action(wake = false, silenced = true))
    }

    @Test
    fun aSilentMicrophoneWithAnotherPauseShutsDownWithTheWakeWordOff() {
        assertEquals(IdleAction.Shutdown, action(wake = false, silenced = true, otherPauses = setOf(PAUSE_REASON_USER)))
    }

    @Test
    fun aPauseWithTheWakeWordOnStaysAndTheLoopRestsWhenItEnds() {
        assertEquals(IdleAction.Stay, action(otherPauses = setOf(PAUSE_REASON_PAGE)))
        assertEquals(IdleAction.Stay, action(silenced = true))
    }

    @Test
    fun wakeWordOnMidRecordingReopensOnceNothingPauses() {
        assertEquals(IdleAction.Reopen, action(reopen = true))
        assertEquals(IdleAction.Stay, action(reopen = true, otherPauses = setOf(PAUSE_REASON_PAGE)))
        assertEquals(IdleAction.Stay, action(reopen = true, silenced = true))
    }

    @Test
    fun aPendingTapHoldsTheServiceUpWhateverPauses() {
        assertEquals(IdleAction.Stay, action(wake = false, tapPending = true))
        assertEquals(IdleAction.Stay, action(wake = false, otherPauses = setOf(PAUSE_REASON_OTHER_APP), tapPending = true))
        assertEquals(IdleAction.Stay, action(wake = false, stopWhenIdle = true, tapPending = true))
    }

    @Test
    fun aRefusedTapShutsDownOnceItIsNoLongerPending() {
        assertEquals(IdleAction.Shutdown, action(wake = false, otherPauses = setOf(PAUSE_REASON_OTHER_APP), tapPending = false))
    }

    @Test
    fun wakeWordOffMidRecordingShutsDownWhenTheCaptureEnds() {
        assertEquals(IdleAction.Shutdown, action(wake = false, stopWhenIdle = true))
        assertEquals(IdleAction.Shutdown, action(wake = true, stopWhenIdle = true, silenced = true))
    }
}
