package dev.utubot.phone.voice

import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.Locale

enum class WakeAction { Pause10, Pause60, Resume, TurnOff, TurnOn }

fun wakeMenuActions(mode: WakeMode): List<WakeAction> = when (mode) {
    WakeMode.On -> listOf(WakeAction.Pause10, WakeAction.Pause60, WakeAction.TurnOff)
    is WakeMode.PausedUntil -> listOf(WakeAction.Resume, WakeAction.TurnOff)
    WakeMode.Off -> listOf(WakeAction.TurnOn)
}

fun wakeActionLabel(action: WakeAction): String = when (action) {
    WakeAction.Pause10 -> "Pause 10 min"
    WakeAction.Pause60 -> "Pause 1 hour"
    WakeAction.Resume -> "Resume now"
    WakeAction.TurnOff -> "Turn off"
    WakeAction.TurnOn -> "Turn on"
}

private val pillTimeFormat = DateTimeFormatter.ofPattern("HH:mm", Locale.ROOT)

fun wakePillText(mode: WakeMode, mic: MicStatus, zone: ZoneId): String = when (mode) {
    WakeMode.On -> "Microphone: ${mic.label}"
    is WakeMode.PausedUntil -> "Paused until ${Instant.ofEpochMilli(mode.atMs).atZone(zone).toLocalTime().format(pillTimeFormat)}"
    WakeMode.Off -> "Wake word off"
}
