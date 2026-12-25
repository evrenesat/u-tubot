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
        VoiceHub.clearServicePauses()
        VoiceHub.resume(PAUSE_REASON_PAGE)
        VoiceHub.resume(PAUSE_REASON_OTHER_APP)
        VoiceHub.listenChanged(ListenState.Listening, "test")
    }

    @After
    fun restore() {
        VoiceHub.setReleaseEnabled(true)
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
}
