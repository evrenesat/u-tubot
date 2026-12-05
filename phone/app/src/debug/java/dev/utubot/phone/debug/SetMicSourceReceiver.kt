package dev.utubot.phone.debug

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.util.Log
import dev.utubot.phone.voice.LOG_TAG
import dev.utubot.phone.voice.MicSource
import dev.utubot.phone.voice.VoiceSettingsStore
import dev.utubot.phone.voice.isDebuggable
import kotlinx.coroutines.runBlocking

/** Debug builds only: `am broadcast -a dev.utubot.phone.debug.SET_MIC_SOURCE --es source Injected` stores the microphone source. */
class SetMicSourceReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (!context.isDebuggable()) return
        val name = intent.getStringExtra("source") ?: return
        val source = MicSource.entries.firstOrNull { it.name == name } ?: return
        Log.i(LOG_TAG, "debug: microphone source set to ${source.name}")
        val pending = goAsync()
        Thread {
            try {
                runBlocking { VoiceSettingsStore(context).saveMicSource(source) }
            } finally {
                pending.finish()
            }
        }.start()
    }
}
