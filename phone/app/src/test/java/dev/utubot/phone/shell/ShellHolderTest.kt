package dev.utubot.phone.shell

import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class ShellHolderTest {
    @Test
    fun onlyTheHoldersOwnWebViewIsReleased() {
        val old = Any()
        val fresh = Any()
        assertTrue(isCurrentWebView(fresh, fresh))
        assertFalse(isCurrentWebView(fresh, old))
        assertFalse(isCurrentWebView(null, null))
        assertFalse(isCurrentWebView(null, old))
        assertFalse(isCurrentWebView(old, null))
    }

    @Test
    fun releaseWithoutAWebViewIsANoOp() {
        val holder = ShellHolder()
        holder.release(null)
        assertNull(holder.webView)
    }
}
