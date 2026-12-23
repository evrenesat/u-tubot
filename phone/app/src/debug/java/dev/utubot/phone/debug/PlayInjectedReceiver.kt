package dev.utubot.phone.debug

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.util.Log
import dev.utubot.phone.voice.InjectedMic
import dev.utubot.phone.voice.LOG_TAG
import dev.utubot.phone.voice.isDebuggable

/**
 * Debug builds only: `am broadcast -a dev.utubot.phone.debug.PLAY_INJECTED` starts the injected WAV from its first frame in the
 * running injected recording (until then the source delivers room noise). A non-debuggable app ignores it.
 */
class PlayInjectedReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (!context.isDebuggable()) return
        val played = InjectedMic.playRunning()
        Log.i(LOG_TAG, "debug: injected file play requested, a recording is ${if (played) "running" else "not running"}")
    }
}
