package dev.utubot.phone.ui

import dev.utubot.phone.voice.VoiceSettings
import dev.utubot.phone.voice.clampMaxRecord

/**
 * The settings an edit of the longest-recording number field stores: the typed seconds kept within the range, and the
 * stored seconds when the text is empty or is not a number. It changes that one field of [current], so a value the
 * service corrected in between (a microphone source, for one) survives the edit.
 */
fun maxRecordEdit(current: VoiceSettings, text: String): VoiceSettings =
    current.copy(maxRecordS = clampMaxRecord(text.toIntOrNull() ?: current.maxRecordS))
