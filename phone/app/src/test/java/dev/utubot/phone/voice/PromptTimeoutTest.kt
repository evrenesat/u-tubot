package dev.utubot.phone.voice

import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.PreferenceDataStoreFactory
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.booleanPreferencesKey
import androidx.datastore.preferences.core.intPreferencesKey
import androidx.datastore.preferences.core.stringPreferencesKey
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

@OptIn(ExperimentalCoroutinesApi::class)
class PromptTimeoutTest {
    @get:Rule val folder = TemporaryFolder()

    private fun raw(): DataStore<Preferences> = PreferenceDataStoreFactory.create { folder.newFile("utubot_voice_${System.nanoTime()}.preferences_pb") }

    private fun store(data: DataStore<Preferences>) = VoiceSettingsStore(data)

    @Test
    fun theDefaultIsOff() {
        assertEquals(0, VoiceSettings().promptTimeoutS)
        assertEquals(0, DEFAULT_PROMPT_TIMEOUT_S)
    }

    @Test
    fun theClampKeepsZeroAndTheRange() {
        assertEquals(0, clampTimeout(0))
        assertEquals(0, clampTimeout(-5))
        assertEquals(20, clampTimeout(20))
        assertEquals(MAX_PROMPT_TIMEOUT_S, clampTimeout(9_999))
        assertEquals(0, MIN_PROMPT_TIMEOUT_S)
    }

    @Test
    fun theLabelIsOffAtZeroAndSecondsOtherwise() {
        assertEquals("Off", promptTimeoutLabel(0))
        assertEquals("20 s", promptTimeoutLabel(20))
        assertEquals("300 s", promptTimeoutLabel(300))
    }

    @Test
    fun aStoredOldDefaultOfFifteenIsNotSetSoTheInstallGetsOff() = runTest {
        val data = raw()
        data.edit { it[intPreferencesKey("prompt_timeout_s")] = 15 }
        assertEquals(0, store(data).settings.first().promptTimeoutS)
    }

    @Test
    fun aStoredTwentyIsKept() = runTest {
        val data = raw()
        data.edit { it[intPreferencesKey("prompt_timeout_s")] = 20 }
        assertEquals(20, store(data).settings.first().promptTimeoutS)
    }

    @Test
    fun aSavedFifteenIsKeptBecauseTheUserChoseIt() = runTest {
        val s = store(raw())
        s.save(VoiceSettings(promptTimeoutS = 15))
        assertEquals(15, s.settings.first().promptTimeoutS)
    }

    @Test
    fun aSavedZeroIsOff() = runTest {
        val s = store(raw())
        s.save(VoiceSettings(promptTimeoutS = 0))
        assertEquals(0, s.settings.first().promptTimeoutS)
    }

    @Test
    fun readAloudTrueBecomesMediumAndFalseBecomesOff() = runTest {
        val on = raw()
        on.edit { it[booleanPreferencesKey("read_aloud")] = true }
        assertEquals(SpokenDetail.Medium, store(on).settings.first().spokenDetail)
        val off = raw()
        off.edit { it[booleanPreferencesKey("read_aloud")] = false }
        assertEquals(SpokenDetail.Off, store(off).settings.first().spokenDetail)
    }

    @Test
    fun aStoredSpokenDetailWinsOverTheOldSwitch() = runTest {
        val data = raw()
        data.edit {
            it[booleanPreferencesKey("read_aloud")] = false
            it[stringPreferencesKey("spoken_detail")] = "full"
        }
        assertEquals(SpokenDetail.Full, store(data).settings.first().spokenDetail)
    }

    @Test
    fun sendAfterDefaultsToThreeSecondsAndSurvivesASave() = runTest {
        val s = store(raw())
        assertEquals(DEFAULT_SEND_AFTER_S, s.settings.first().sendAfterS)
        s.save(VoiceSettings(sendAfterS = MIN_SEND_AFTER_S))
        assertEquals(MIN_SEND_AFTER_S, s.settings.first().sendAfterS)
    }

    @Test
    fun aStoredSendAfterIsClampedToTheRange() = runTest {
        val data = raw()
        data.edit { it[intPreferencesKey("send_after_s")] = 99 }
        assertEquals(MAX_SEND_AFTER_S, store(data).settings.first().sendAfterS)
        val negative = raw()
        negative.edit { it[intPreferencesKey("send_after_s")] = -4 }
        assertEquals(MIN_SEND_AFTER_S, store(negative).settings.first().sendAfterS)
    }

    @Test
    fun theSendAfterLabelIsAtOnceAtZeroAndSecondsOtherwise() {
        assertEquals("At once", sendAfterLabel(0))
        assertEquals("3 s", sendAfterLabel(DEFAULT_SEND_AFTER_S))
        assertEquals("10 s", sendAfterLabel(MAX_SEND_AFTER_S))
    }

    @Test
    fun noSettingsMeansMediumAndSurvivesASave() = runTest {
        val s = store(raw())
        assertEquals(SpokenDetail.Medium, s.settings.first().spokenDetail)
        s.save(VoiceSettings(spokenDetail = SpokenDetail.Short))
        assertEquals(SpokenDetail.Short, s.settings.first().spokenDetail)
    }
}
