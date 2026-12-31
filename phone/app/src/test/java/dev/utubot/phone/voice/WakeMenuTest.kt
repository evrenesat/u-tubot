package dev.utubot.phone.voice

import java.time.Instant
import java.time.ZoneId
import org.junit.Assert.assertEquals
import org.junit.Test

class WakeMenuTest {
    @Test
    fun actionsPerMode() {
        assertEquals(
            listOf(WakeAction.Pause10, WakeAction.Pause60, WakeAction.TurnOff),
            wakeMenuActions(WakeMode.On),
        )
        assertEquals(
            listOf(WakeAction.Resume, WakeAction.TurnOff),
            wakeMenuActions(WakeMode.PausedUntil(1_000L)),
        )
        assertEquals(listOf(WakeAction.TurnOn), wakeMenuActions(WakeMode.Off))
    }

    @Test
    fun labels() {
        assertEquals("Pause 10 min", wakeActionLabel(WakeAction.Pause10))
        assertEquals("Pause 1 hour", wakeActionLabel(WakeAction.Pause60))
        assertEquals("Resume now", wakeActionLabel(WakeAction.Resume))
        assertEquals("Turn off", wakeActionLabel(WakeAction.TurnOff))
        assertEquals("Turn on", wakeActionLabel(WakeAction.TurnOn))
    }

    @Test
    fun pillOnKeepsTodaysMicrophoneText() {
        assertEquals(
            "Microphone: released for another app",
            wakePillText(WakeMode.On, MicStatus.Released, ZoneId.of("UTC")),
        )
    }

    @Test
    fun pillPausedShowsTheEndInUtc() {
        val at = Instant.parse("2026-12-31T14:35:00Z").toEpochMilli()
        assertEquals(
            "Paused until 14:35",
            wakePillText(WakeMode.PausedUntil(at), MicStatus.Listening, ZoneId.of("UTC")),
        )
    }

    @Test
    fun pillOffShowsWakeWordOff() {
        assertEquals(
            "Wake word off",
            wakePillText(WakeMode.Off, MicStatus.Listening, ZoneId.of("UTC")),
        )
    }

    @Test
    fun pillPausedShowsTheLocalTime() {
        val at = Instant.parse("2026-12-31T14:35:00Z").toEpochMilli()
        assertEquals(
            "Paused until 15:35",
            wakePillText(WakeMode.PausedUntil(at), MicStatus.Listening, ZoneId.of("Europe/Amsterdam")),
        )
    }
}
