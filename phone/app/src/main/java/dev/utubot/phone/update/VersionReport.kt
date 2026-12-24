package dev.utubot.phone.update

import android.content.Context
import dev.utubot.phone.net.PhoneApi
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import kotlinx.serialization.json.putJsonObject

private const val REPORT_SCHEMA = 1
private const val FLAVOR = "phone"

/** The once-per-build build report: the documented device-report shape (schema 1, `app.flavor` "phone"), so the server can tell which build a phone runs. */
fun versionReportBody(version: String, code: Int, model: String, sdk: Int): String {
    val body = buildJsonObject {
        put("schema", REPORT_SCHEMA)
        putJsonObject("app") {
            put("version", version)
            put("code", code)
            put("flavor", FLAVOR)
        }
        putJsonObject("device") {
            put("model", model)
            put("sdk", sdk)
        }
        put("failures", JsonArray(emptyList()))
        put("events", JsonArray(emptyList()))
    }
    return body.toString()
}

/** The version already told and the one to tell next; the store of [VersionReporter]. */
interface VersionReportStore {
    fun reported(): String?
    fun remember(version: String)
}

/** Tells the server which build this phone runs, once per build; a send that failed is told again on the next check. */
class VersionReporter(private val store: VersionReportStore, private val api: PhoneApi) {
    suspend fun report(version: String, code: Int, model: String, sdk: Int) {
        if (store.reported() == version) return
        try {
            api.uploadReport(versionReportBody(version, code, model, sdk))
            store.remember(version)
        } catch (_: Exception) {
            // the next check tells again
        }
    }
}

/** The build report's once-per-build store, kept in the update preferences. */
class PrefsVersionReportStore(context: Context) : VersionReportStore {
    private val prefs = context.getSharedPreferences(UPDATE_PREFS, Context.MODE_PRIVATE)

    override fun reported() = prefs.getString(VERSION_REPORTED, null)

    override fun remember(version: String) {
        prefs.edit().putString(VERSION_REPORTED, version).apply()
    }

    private companion object {
        const val VERSION_REPORTED = "version_reported"
    }
}