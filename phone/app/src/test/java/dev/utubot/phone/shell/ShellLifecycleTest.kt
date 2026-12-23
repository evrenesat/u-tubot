package dev.utubot.phone.shell

import org.junit.Assert.assertEquals
import org.junit.Test

class ShellLifecycleTest {
    @Test
    fun startAlwaysResumesThePage() {
        assertEquals(WebAction.Resume, webAction(ShellEvent.Start, listensInBackground = false))
        assertEquals(WebAction.Resume, webAction(ShellEvent.Start, listensInBackground = true))
    }

    @Test
    fun releaseAlwaysDestroysThePage() {
        assertEquals(WebAction.Destroy, webAction(ShellEvent.Release, listensInBackground = false))
        assertEquals(WebAction.Destroy, webAction(ShellEvent.Release, listensInBackground = true))
    }

    @Test
    fun stopPausesThePageOnlyWhenItDoesNotListenInBackground() {
        assertEquals(WebAction.Pause, webAction(ShellEvent.Stop, listensInBackground = false))
        assertEquals(WebAction.None, webAction(ShellEvent.Stop, listensInBackground = true))
    }
}