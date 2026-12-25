package dev.utubot.phone.data

import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.PreferenceDataStoreFactory
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.booleanPreferencesKey
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.intPreferencesKey
import androidx.datastore.preferences.core.stringPreferencesKey
import dev.utubot.phone.ui.ThemeMode
import dev.utubot.phone.voice.Sensitivity
import dev.utubot.phone.voice.SpokenDetail
import dev.utubot.phone.voice.VoiceSettings
import dev.utubot.phone.voice.VoiceSettingsStore
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

@OptIn(ExperimentalCoroutinesApi::class)
class AppSettingsStoreTest {
    @get:Rule val folder = TemporaryFolder()

    private fun data(name: String): DataStore<Preferences> =
        PreferenceDataStoreFactory.create { folder.newFile("utubot_${name}_${System.nanoTime()}.preferences_pb") }

    private fun appStore(data: DataStore<Preferences>) = AppSettingsStore(data)

    private fun voiceStore(data: DataStore<Preferences>) = VoiceSettingsStore(data)

    @Test
    fun theAppSettingsAreTheDefaultsOfAFreshInstall() = runTest {
        val settings = appStore(data("fresh")).settings.first()
        assertEquals(ThemeMode.Auto, settings.themeMode)
        assertTrue(settings.autoUpdate)
        assertTrue(settings.wifiOnly)
        assertFalse(settings.standOnCharger)
    }

    @Test
    fun theKeysAnEarlierReleaseWroteAreReadBack() = runTest {
        val data = data("old")
        data.edit {
            it[stringPreferencesKey("theme_mode")] = ThemeMode.Night.param
            it[booleanPreferencesKey("auto_update")] = false
            it[booleanPreferencesKey("update_wifi_only")] = false
            it[booleanPreferencesKey("stand_on_charger")] = true
            it[stringPreferencesKey("wake_sensitivity")] = Sensitivity.High.name
            it[intPreferencesKey("max_record_s")] = 30
        }
        val app = appStore(data).settings.first()
        val voice = voiceStore(data).settings.first()
        assertEquals(ThemeMode.Night, app.themeMode)
        assertFalse(app.autoUpdate)
        assertFalse(app.wifiOnly)
        assertTrue(app.standOnCharger)
        assertEquals(Sensitivity.High, voice.sensitivity)
        assertEquals(30, voice.maxRecordS)
    }

    @Test
    fun savingTheAppSettingsLeavesTheVoiceSettingsAsTheyWere() = runTest {
        val data = data("app")
        val voice = voiceStore(data)
        voice.save(VoiceSettings(sensitivity = Sensitivity.High, maxRecordS = 45, releaseMicForOtherApps = false))
        val before = voice.settings.first()
        appStore(data).save(AppSettings(themeMode = ThemeMode.Day, autoUpdate = false, wifiOnly = false, standOnCharger = true))
        val app = appStore(data).settings.first()
        assertEquals(ThemeMode.Day, app.themeMode)
        assertFalse(app.autoUpdate)
        assertFalse(app.wifiOnly)
        assertTrue(app.standOnCharger)
        assertEquals(before, voice.settings.first())
    }

    @Test
    fun savingTheVoiceSettingsLeavesTheAppSettingsAsTheyWere() = runTest {
        val data = data("voice")
        val app = appStore(data)
        app.save(AppSettings(themeMode = ThemeMode.Night, autoUpdate = false, wifiOnly = false, standOnCharger = true))
        voiceStore(data).save(VoiceSettings(sensitivity = Sensitivity.Low, spokenDetail = SpokenDetail.Off))
        val read = app.settings.first()
        assertEquals(ThemeMode.Night, read.themeMode)
        assertFalse(read.autoUpdate)
        assertFalse(read.wifiOnly)
        assertTrue(read.standOnCharger)
    }

    @Test
    fun savingTheVoiceSettingsKeepsTheSendAfterOfTheAppStore() = runTest {
        val data = data("send-after")
        val voice = voiceStore(data)
        voice.save(VoiceSettings(sendAfterS = 7))
        appStore(data).save(AppSettings(themeMode = ThemeMode.Day, autoUpdate = false))
        assertEquals(7, voice.settings.first().sendAfterS)
    }
}