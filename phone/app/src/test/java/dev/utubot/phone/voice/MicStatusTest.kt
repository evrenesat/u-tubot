package dev.utubot.phone.voice

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class MicStatusTest {
    @Test
    fun theStatusFollowsTheRealStates() {
        assertEquals(MicStatus.Off, micStatusOf(ListenState.Stopped, silent = false, pauses = emptySet()))
        assertEquals(MicStatus.Off, micStatusOf(ListenState.Starting, silent = false, pauses = emptySet()))
        assertEquals(MicStatus.Listening, micStatusOf(ListenState.Listening, silent = false, pauses = emptySet()))
        assertEquals(MicStatus.Listening, micStatusOf(ListenState.Capturing, silent = false, pauses = emptySet()))
        assertEquals(MicStatus.Released, micStatusOf(ListenState.Paused, silent = false, pauses = setOf(PAUSE_REASON_OTHER_APP)))
        assertEquals(MicStatus.Silent, micStatusOf(ListenState.Paused, silent = true, pauses = setOf(PAUSE_REASON_SILENT)))
    }

    @Test
    fun aSilencedMicrophoneWinsOverOtherPauses() {
        assertEquals(MicStatus.Silent, micStatusOf(ListenState.Paused, silent = true, pauses = setOf(PAUSE_REASON_PAGE, PAUSE_REASON_SILENT)))
    }

    @Test
    fun theOwnersPauseShowsWhileTheMicrophoneIsStillSilent() {
        assertEquals(MicStatus.UserPaused, micStatusOf(ListenState.Paused, silent = true, pauses = setOf(PAUSE_REASON_USER, PAUSE_REASON_SILENT)))
        assertEquals(MicStatus.UserPaused, micStatusOf(ListenState.Paused, silent = false, pauses = setOf(PAUSE_REASON_USER)))
    }

    @Test
    fun theOwnersPauseIsToldApartFromOtherPauses() {
        assertEquals(MicStatus.UserPaused, micStatusOf(ListenState.Paused, silent = false, pauses = setOf(PAUSE_REASON_USER)))
        assertEquals(MicStatus.Released, micStatusOf(ListenState.Paused, silent = false, pauses = setOf(PAUSE_REASON_COURTESY)))
    }

    @Test
    fun theWordsAreTheOnesTheOwnerSees() {
        assertEquals("listening", MicStatus.Listening.label)
        assertEquals("released for another app", MicStatus.Released.label)
        assertEquals("silent (another app has priority)", MicStatus.Silent.label)
        assertEquals("off", MicStatus.Off.label)
        assertEquals("paused-by-you", MicStatus.UserPaused.key)
    }

    @Test
    fun asleepWinsOverEveryOtherStatus() {
        assertEquals(MicStatus.Asleep, micStatusOf(ListenState.Stopped, silent = false, pauses = emptySet(), asleep = true))
        assertEquals(MicStatus.Asleep, micStatusOf(ListenState.Listening, silent = false, pauses = emptySet(), asleep = true))
        assertEquals(MicStatus.Asleep, micStatusOf(ListenState.Paused, silent = true, pauses = setOf(PAUSE_REASON_USER), asleep = true))
        assertEquals(MicStatus.Listening, micStatusOf(ListenState.Listening, silent = false, pauses = emptySet()))
        assertEquals("asleep", MicStatus.Asleep.key)
        assertEquals("asleep (tap to wake)", MicStatus.Asleep.label)
    }

    @Test
    fun aChangeIsLoggedOnceWithItsReason() {
        val logs = mutableListOf<String>()
        val tracker = MicStatusTracker { logs += it }
        tracker.update(MicStatus.Listening, "running")
        tracker.update(MicStatus.Released, "other-app")
        tracker.update(MicStatus.Released, "again")
        tracker.update(MicStatus.Listening, "released")
        assertEquals(
            listOf(
                "mic state off->listening reason=running",
                "mic state listening->released reason=other-app",
                "mic state released->listening reason=released",
            ),
            logs,
        )
    }

    @Test
    fun aCallOrAScreenOffWithoutWakeWordReleasesTheMicrophone() {
        assertTrue(releaseForCourtesy(inCall = true, screenOn = true, wakeEnabled = true))
        assertTrue(releaseForCourtesy(inCall = true, screenOn = false, wakeEnabled = true))
        assertTrue(releaseForCourtesy(inCall = false, screenOn = false, wakeEnabled = false))
    }

    @Test
    fun aScreenOffWithTheWakeWordOnKeepsTheMicrophone() {
        assertFalse(releaseForCourtesy(inCall = false, screenOn = false, wakeEnabled = true))
        assertFalse(releaseForCourtesy(inCall = false, screenOn = true, wakeEnabled = false))
        assertFalse(releaseForCourtesy(inCall = false, screenOn = true, wakeEnabled = true))
    }

    @Test
    fun callModesAreInCallAndInCommunication() {
        assertTrue(isCallMode(AUDIO_MODE_IN_CALL))
        assertTrue(isCallMode(AUDIO_MODE_IN_COMMUNICATION))
        assertFalse(isCallMode(0))
        assertFalse(isCallMode(1))
    }
}
