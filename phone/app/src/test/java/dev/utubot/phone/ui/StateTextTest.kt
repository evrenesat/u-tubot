package dev.utubot.phone.ui

import dev.utubot.phone.voice.VoiceState
import dev.utubot.phone.voice.VoiceStatus
import org.junit.Assert.assertEquals
import org.junit.Test

class StateTextTest {

    private fun status(state: VoiceState, wakeActive: Boolean = false, phrase: String = "", elapsedS: Int = 0) =
        VoiceStatus(state = state, elapsedS = elapsedS, wakeActive = wakeActive, wakePhrase = phrase)

    @Test
    fun idleAndListeningWithNoWakeWordSayTapTheMic() {
        assertEquals("Tap the mic to ask", stateText(status(VoiceState.Idle), wakeConfigured = false))
        assertEquals("Tap the mic to ask", stateText(status(VoiceState.Listening), wakeConfigured = false))
    }

    @Test
    fun listeningWithAWakeWordNamesThePhrase() {
        assertEquals(
            "Say hey jarvis or tap the mic",
            stateText(status(VoiceState.Listening, wakeActive = true, phrase = "hey jarvis"), wakeConfigured = true),
        )
    }

    @Test
    fun recordingShowsTheCaptionAndTheRunningSeconds() {
        assertEquals("Listening. Tap to send. 12s", stateText(status(VoiceState.Recording, elapsedS = 12), wakeConfigured = false))
    }

    @Test
    fun theCapShowsADraftCaptionAndUnderstandingWhileThinking() {
        assertEquals("The recording hit its limit. Tap to send.", stateText(status(VoiceState.Draft), wakeConfigured = false))
        assertEquals("Understanding...", stateText(status(VoiceState.Transcribing), wakeConfigured = false))
        assertEquals("Understanding...", stateText(status(VoiceState.Asking), wakeConfigured = false))
    }

    @Test
    fun speakingSaysTapToStop() {
        assertEquals("Speaking… tap to stop", stateText(status(VoiceState.Speaking), wakeConfigured = false))
    }
}
