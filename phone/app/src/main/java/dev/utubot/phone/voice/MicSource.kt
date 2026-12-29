package dev.utubot.phone.voice

import android.content.Context
import android.content.pm.ApplicationInfo
import android.media.MediaRecorder

/**
 * Which Android audio source the wake word reads; a hidden setting, applied when listening starts. [Injected] reads a WAV file
 * instead of the microphone: it exists in debug builds only (see [fromParam]); release builds refuse it.
 */
enum class MicSource(val label: String, val audioSource: Int, val help: String) {
    VoiceRecognition(
        "Voice recognition",
        MediaRecorder.AudioSource.VOICE_RECOGNITION,
        "Tuned for speech with a steady level. The default and the best choice.",
    ),
    Mic(
        "Microphone",
        MediaRecorder.AudioSource.MIC,
        "The general source. Many phones add automatic gain here, so the level changes.",
    ),
    Unprocessed(
        "Unprocessed",
        MediaRecorder.AudioSource.UNPROCESSED,
        "Raw sound with no gain or noise handling: quiet and noisy. Not on every phone.",
    ),
    Injected(
        "Injected file",
        MediaRecorder.AudioSource.MIC,
        "Test builds only: plays a file instead of the microphone.",
    );

    companion object {
        /** The stored name; [Injected] is read as [VoiceRecognition] unless the build is debuggable. */
        fun fromParam(value: String?, debuggable: Boolean = false): MicSource {
            val source = entries.firstOrNull { it.name == value } ?: VoiceRecognition
            return if (source == Injected && !debuggable) VoiceRecognition else source
        }
    }
}

fun Context.isDebuggable(): Boolean = applicationInfo.flags and ApplicationInfo.FLAG_DEBUGGABLE != 0
