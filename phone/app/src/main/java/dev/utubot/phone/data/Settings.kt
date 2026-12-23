package dev.utubot.phone.data

import android.content.Context
import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.stringPreferencesKey
import androidx.datastore.preferences.preferencesDataStore
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.map

private val Context.store: DataStore<Preferences> by preferencesDataStore(name = "utubot_phone")

data class Pairing(val server: String, val token: String, val user: String?)

class PairingStore(private val context: Context) {
    private val server = stringPreferencesKey("server")
    private val token = stringPreferencesKey("token")
    private val user = stringPreferencesKey("user")

    val pairing: Flow<Pairing?> = context.store.data.map { prefs ->
        val s = prefs[server]
        val t = prefs[token]
        if (s.isNullOrBlank() || t.isNullOrBlank()) null else Pairing(s, t, prefs[user])
    }

    suspend fun save(value: Pairing) {
        context.store.edit {
            it[server] = value.server
            it[token] = value.token
            if (value.user != null) it[user] = value.user else it.remove(user)
        }
    }

    suspend fun clear() {
        context.store.edit {
            it.remove(server)
            it.remove(token)
            it.remove(user)
        }
    }
}
