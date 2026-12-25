package dev.utubot.phone.shell

import org.junit.Assert.assertEquals
import org.junit.Test

class ShellLifecycleTest {
    @Test
    fun startResumesThePage() {
        assertEquals(WebAction.Resume, webAction(ShellEvent.Start, listensInBackground = false))
        assertEquals(WebAction.Resume, webAction(ShellEvent.Start, listensInBackground = true))
    }

    @Test
    fun stopPausesThePageUnlessTheVoiceServiceStaysAlive() {
        assertEquals(WebAction.Pause, webAction(ShellEvent.Stop, listensInBackground = false))
        assertEquals(WebAction.None, webAction(ShellEvent.Stop, listensInBackground = true))
    }

    @Test
    fun releaseDestroysThePage() {
        assertEquals(WebAction.Destroy, webAction(ShellEvent.Release, listensInBackground = false))
        assertEquals(WebAction.Destroy, webAction(ShellEvent.Release, listensInBackground = true))
    }
}