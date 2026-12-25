package dev.utubot.phone.voice

import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

class HubCoexistenceTest {
    @Before
    fun clean() {
        VoiceHub.setReleaseEnabled(true)
        VoiceHub.setSleeping(false)
        VoiceHub.silentChanged(false, "test")
        VoiceHub.clearServicePauses()
        VoiceHub.resume(PAUSE_REASON_PAGE)
        VoiceHub.resume(PAUSE_REASON_OTHER_APP)
        VoiceHub.listenChanged(ListenState.Listening, "test")
    }

    @After
    fun restore() {
        VoiceHub.setReleaseEnabled(true)
        VoiceHub.setSleeping(false)
        VoiceHub.silentChanged(false, "test")
        VoiceHub.clearServicePauses()
        VoiceHub.listenChanged(ListenState.Stopped, "test")
    }

    @Test
    fun withTheSettingOffACallOrAScreenOffDoesNotRelease() {
        VoiceHub.setReleaseEnabled(false)
        VoiceHub.pause(PAUSE_REASON_COURTESY)
        assertFalse(VoiceHub.paused.value)
        assertEquals(MicStatus.Listening, VoiceHub.mic.value)
    }

    @Test
    fun withTheSettingOnACallReleasesAndTheSettingOffDropsItLater() {
        VoiceHub.pause(PAUSE_REASON_COURTESY)
        assertTrue(VoiceHub.paused.value)
        VoiceHub.setReleaseEnabled(false)
        assertFalse(VoiceHub.paused.value)
    }

    @Test
    fun aSilenceStillReleasesWithTheSettingOff() {
        VoiceHub.setReleaseEnabled(false)
        VoiceHub.silentChanged(true, "silent")
        VoiceHub.pause(PAUSE_REASON_SILENT)
        assertTrue(VoiceHub.paused.value)
        assertEquals(MicStatus.Silent, VoiceHub.mic.value)
    }

    @Test
    fun aPauseOverASilenceShowsTheOwnersPauseAfterTheRetryClearsTheSilence() {
        VoiceHub.silentChanged(true, "silent")
        VoiceHub.pause(PAUSE_REASON_SILENT)
        VoiceHub.pause(PAUSE_REASON_USER)
        assertEquals(MicStatus.UserPaused, VoiceHub.mic.value)
        VoiceHub.silentChanged(false, "retry")
        VoiceHub.resume(PAUSE_REASON_SILENT)
        assertEquals(MicStatus.UserPaused, VoiceHub.mic.value)
    }

    @Test
    fun aTapWhilePausedSaysWhyTheRecordingDidNotStart() {
        VoiceHub.pause(PAUSE_REASON_USER)
        assertEquals("Microphone released (paused by you). Recording did not start.", VoiceHub.pausedText())
    }

    @Test
    fun leavingTheAppEndsThePagePause() {
        VoiceHub.pause(PAUSE_REASON_PAGE)
        assertTrue(VoiceHub.paused.value)
        VoiceHub.pageLeft()
        assertFalse(VoiceHub.paused.value)
        assertEquals(MicStatus.Listening, VoiceHub.mic.value)
    }

    @Test
    fun leavingTheAppKeepsTheOwnersPause() {
        VoiceHub.pause(PAUSE_REASON_USER)
        VoiceHub.pause(PAUSE_REASON_PAGE)
        VoiceHub.pageLeft()
        assertTrue(VoiceHub.isPaused(PAUSE_REASON_USER))
        assertEquals(MicStatus.UserPaused, VoiceHub.mic.value)
    }

    @Test
    fun aServiceThatSleptShowsAsleepUntilItWakes() {
        VoiceHub.setSleeping(true)
        assertTrue(VoiceHub.sleeping.value)
        assertEquals(MicStatus.Asleep, VoiceHub.mic.value)
        VoiceHub.setSleeping(false)
        assertFalse(VoiceHub.sleeping.value)
        assertEquals(MicStatus.Listening, VoiceHub.mic.value)
    }

    /** The wake both ACTION_WAKE and ACTION_TAP perform before begin: the refusal a tap can get must stop claiming asleep. */
    @Test
    fun aWakeEndsTheAsleepClaimInARefusal() {
        VoiceHub.setSleeping(true)
        assertTrue(VoiceHub.pausedText().startsWith("Microphone asleep"))
        VoiceHub.setSleeping(false)
        assertFalse(VoiceHub.pausedText().contains("asleep"))
    }

    /** The shutdown's order on the hub: the machine stops first, then the sleeping flag clears; a stopped service shows off, never asleep. */
    @Test
    fun aShutdownOfASleepingServiceEndsOff() {
        VoiceHub.setSleeping(true)
        VoiceHub.listenChanged(ListenState.Stopped, "shutdown")
        VoiceHub.setSleeping(false)
        assertFalse(VoiceHub.sleeping.value)
        assertEquals(MicStatus.Off, VoiceHub.mic.value)
    }
}
