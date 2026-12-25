package dev.utubot.phone.data

import android.content.Context
import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.booleanPreferencesKey
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.stringPreferencesKey
import dev.utubot.phone.ui.ThemeMode
import dev.utubot.phone.voice.voiceStore
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.map

private const val THEME_KEY = "theme_mode"
private const val AUTO_UPDATE_KEY = "auto_update"
private const val WIFI_ONLY_KEY = "update_wifi_only"
private const val STAND_ON_CHARGER_KEY = "stand_on_charger"

/** The settings of the app itself; the voice ones live in `voice/VoiceSettings.kt`, over the same stored file. */
data class AppSettings(
    val themeMode: ThemeMode = ThemeMode.Auto,
    val autoUpdate: Boolean = true,
    val wifiOnly: Boolean = true,
    val standOnCharger: Boolean = false,
)

class AppSettingsStore internal constructor(private val store: DataStore<Preferences>) {
    constructor(context: Context) : this(context.voiceStore)

    private val theme = stringPreferencesKey(THEME_KEY)
    private val autoUpdateKey = booleanPreferencesKey(AUTO_UPDATE_KEY)
    private val wifiOnlyKey = booleanPreferencesKey(WIFI_ONLY_KEY)
    private val standOnChargerKey = booleanPreferencesKey(STAND_ON_CHARGER_KEY)

    val settings: Flow<AppSettings> = store.data.map { prefs ->
        val defaults = AppSettings()
        AppSettings(
            themeMode = ThemeMode.fromParam(prefs[theme]),
            autoUpdate = prefs[autoUpdateKey] ?: defaults.autoUpdate,
            wifiOnly = prefs[wifiOnlyKey] ?: defaults.wifiOnly,
            standOnCharger = prefs[standOnChargerKey] ?: defaults.standOnCharger,
        )
    }

    suspend fun save(value: AppSettings) {
        store.edit {
            it[theme] = value.themeMode.param
            it[autoUpdateKey] = value.autoUpdate
            it[wifiOnlyKey] = value.wifiOnly
            it[standOnChargerKey] = value.standOnCharger
        }
    }
}