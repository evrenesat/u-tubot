package dev.utubot.phone.voice

import android.media.MediaRecorder

/** Which Android audio source the wake word reads; a hidden setting, applied when listening starts. */
enum class MicSource(val label: String, val audioSource: Int) {
    VoiceRecognition("Voice recognition", MediaRecorder.AudioSource.VOICE_RECOGNITION),
    Mic("Microphone", MediaRecorder.AudioSource.MIC),
    Unprocessed("Unprocessed", MediaRecorder.AudioSource.UNPROCESSED);

    companion object {
        fun fromParam(value: String?): MicSource = entries.firstOrNull { it.name == value } ?: VoiceRecognition
    }
}
