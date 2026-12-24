package dev.utubot.phone.ui

import dev.utubot.phone.voice.MAX_MAX_RECORD_S
import dev.utubot.phone.voice.MIN_MAX_RECORD_S
import dev.utubot.phone.voice.MicSource
import dev.utubot.phone.voice.VoiceSettings
import org.junit.Assert.assertEquals
import org.junit.Test

/** The longest-recording field of Settings: what an edit stores, and what it leaves alone. */
class SettingsEditsTest {
    @Test
    fun typedSecondsAreStored() {
        assertEquals(90, maxRecordEdit(VoiceSettings(), "90").maxRecordS)
    }

    @Test
    fun emptyOrBadTextKeepsTheStoredSeconds() {
        val stored = VoiceSettings(maxRecordS = 120)
        assertEquals(120, maxRecordEdit(stored, "").maxRecordS)
        assertEquals(120, maxRecordEdit(stored, "abc").maxRecordS)
    }

    @Test
    fun secondsOutsideTheRangeAreClamped() {
        assertEquals(MIN_MAX_RECORD_S, maxRecordEdit(VoiceSettings(), "1").maxRecordS)
        assertEquals(MAX_MAX_RECORD_S, maxRecordEdit(VoiceSettings(), "999").maxRecordS)
    }

    @Test
    fun oneFieldEditKeepsAValueThatChangedInBetween() {
        val corrected = VoiceSettings(micSource = MicSource.Unprocessed, inputGain = 2.5f)
        val edited = maxRecordEdit(corrected, "60")
        assertEquals(MicSource.Unprocessed, edited.micSource)
        assertEquals(2.5f, edited.inputGain, 0f)
        assertEquals(60, edited.maxRecordS)
    }
}
