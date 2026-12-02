package dev.utubot.phone.voice

import android.content.Context
import android.media.AudioManager
import android.media.ToneGenerator
import android.os.VibrationEffect
import android.os.Vibrator

private const val TONE_VOLUME = 80
private const val TONE_MS = 120
private const val HEARD_BUZZ_MS = 60L
private const val DONE_BUZZ_MS = 30L

/** A short beep and buzz so the user knows the wake word or tap was heard, and when recording stops. */
class AndroidCue(context: Context) : Cue {
    private val vibrator = context.getSystemService(Vibrator::class.java)
    private val tone = ToneGenerator(AudioManager.STREAM_NOTIFICATION, TONE_VOLUME)

    override fun heard() = play(ToneGenerator.TONE_PROP_BEEP, HEARD_BUZZ_MS)

    override fun finished() = play(ToneGenerator.TONE_PROP_ACK, DONE_BUZZ_MS)

    private fun play(toneType: Int, buzzMs: Long) {
        tone.startTone(toneType, TONE_MS)
        vibrator?.vibrate(VibrationEffect.createOneShot(buzzMs, VibrationEffect.DEFAULT_AMPLITUDE))
    }

    fun release() = tone.release()
}
