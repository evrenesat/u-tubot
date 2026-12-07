package dev.utubot.phone.voice

import android.content.Context
import dev.utubot.phone.net.PhoneApi
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.addJsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import kotlinx.serialization.json.putJsonArray
import kotlinx.serialization.json.putJsonObject

private const val MS_PER_SECOND = 1000L
private const val REPORT_SCHEMA = 1
private const val FLAVOR = "phone"

/** Counts waiting for the next upload; survive a restart of the service. */
interface WakeCountStore {
    fun add(counts: WakeCounts)
    fun pending(): WakeCounts

    /** Takes what was uploaded off the pending counts (what was added meanwhile stays). */
    fun settle(uploaded: WakeCounts)
    fun periodStartMs(): Long

    /** Wake trigger events waiting for the next upload, oldest first, at most [MAX_PENDING_EVENTS]. */
    fun pendingEvents(): List<WakeEvent> = emptyList()
    fun addEvents(events: List<WakeEvent>) = Unit

    /** Drops the first [count] events, the ones an upload carried. */
    fun settleEvents(count: Int) = Unit
}

const val MAX_PENDING_EVENTS = 200

class PrefsWakeCountStore(context: Context, private val clock: () -> Long = System::currentTimeMillis) : WakeCountStore {
    private val prefs = context.getSharedPreferences("utubot_wake_counts", Context.MODE_PRIVATE)

    @Synchronized
    override fun add(counts: WakeCounts) {
        if (counts.isEmpty) return
        val before = pending()
        write(before + counts, if (before.isEmpty) clock() else periodStartMs())
    }

    @Synchronized
    override fun pending() = WakeCounts(
        listeningMs = prefs.getLong(LISTENING, 0),
        triggers = prefs.getInt(TRIGGERS, 0),
        falseTriggers = prefs.getInt(FALSE_TRIGGERS, 0),
        overruns = prefs.getInt(OVERRUNS, 0),
        bargeInTriggers = prefs.getInt(BARGE_IN_TRIGGERS, 0),
        bargeInFalseTriggers = prefs.getInt(BARGE_IN_FALSE_TRIGGERS, 0),
    )

    @Synchronized
    override fun settle(uploaded: WakeCounts) {
        val now = pending()
        val rest = WakeCounts(
            (now.listeningMs - uploaded.listeningMs).coerceAtLeast(0),
            (now.triggers - uploaded.triggers).coerceAtLeast(0),
            (now.falseTriggers - uploaded.falseTriggers).coerceAtLeast(0),
            (now.overruns - uploaded.overruns).coerceAtLeast(0),
            (now.bargeInTriggers - uploaded.bargeInTriggers).coerceAtLeast(0),
            (now.bargeInFalseTriggers - uploaded.bargeInFalseTriggers).coerceAtLeast(0),
        )
        write(rest, clock())
    }

    override fun periodStartMs(): Long = prefs.getLong(PERIOD_START, clock())

    @Synchronized
    override fun pendingEvents(): List<WakeEvent> = prefs.getString(EVENTS, "").orEmpty()
        .split(EVENT_SEPARATOR).mapNotNull { parseEvent(it) }

    @Synchronized
    override fun addEvents(events: List<WakeEvent>) {
        if (events.isEmpty()) return
        val kept = (pendingEvents() + events).takeLast(MAX_PENDING_EVENTS)
        prefs.edit().putString(EVENTS, kept.joinToString(EVENT_SEPARATOR) { formatEvent(it) }).apply()
    }

    @Synchronized
    override fun settleEvents(count: Int) {
        val rest = pendingEvents().drop(count)
        prefs.edit().putString(EVENTS, rest.joinToString(EVENT_SEPARATOR) { formatEvent(it) }).apply()
    }

    private fun write(counts: WakeCounts, periodStart: Long) {
        prefs.edit()
            .putLong(LISTENING, counts.listeningMs)
            .putInt(TRIGGERS, counts.triggers)
            .putInt(FALSE_TRIGGERS, counts.falseTriggers)
            .putInt(OVERRUNS, counts.overruns)
            .putInt(BARGE_IN_TRIGGERS, counts.bargeInTriggers)
            .putInt(BARGE_IN_FALSE_TRIGGERS, counts.bargeInFalseTriggers)
            .putLong(PERIOD_START, periodStart)
            .apply()
    }

    private companion object {
        const val LISTENING = "listening_ms"
        const val TRIGGERS = "triggers"
        const val FALSE_TRIGGERS = "false_triggers"
        const val OVERRUNS = "overruns"
        const val BARGE_IN_TRIGGERS = "barge_in_triggers"
        const val BARGE_IN_FALSE_TRIGGERS = "barge_in_false_triggers"
        const val PERIOD_START = "period_start_ms"
        const val EVENTS = "wake_events"
    }
}

private const val EVENT_SEPARATOR = ";"
private const val EVENT_FIELDS = "|"
private const val EVENT_COUNT = 5

private fun formatEvent(e: WakeEvent): String =
    listOf(e.atMs, e.score, e.voicedMs, e.recS, e.outcome).joinToString(EVENT_FIELDS)

private fun parseEvent(text: String): WakeEvent? {
    val f = text.split(EVENT_FIELDS)
    if (f.size != EVENT_COUNT) return null
    return WakeEvent(
        atMs = f[0].toLongOrNull() ?: return null,
        score = f[1].toFloatOrNull() ?: return null,
        voicedMs = f[2].toLongOrNull() ?: return null,
        recS = f[3].toIntOrNull() ?: return null,
        outcome = f[4],
    )
}

/** Who and what the counts are about; no audio and no text ever goes in. */
data class ReportContext(
    val appVersion: String,
    val appCode: Int,
    val deviceModel: String,
    val sdk: Int,
    val phrase: String,
    val modelVersion: String,
    val sensitivity: String,
)

/** The device report body (`POST /v1/device/reports`, the TV's schema 1) with a `wake` object of counters and trigger events. */
fun wakeReportBody(
    context: ReportContext,
    counts: WakeCounts,
    periodStartMs: Long,
    periodEndMs: Long,
    events: List<WakeEvent> = emptyList(),
): String {
    val body: JsonObject = buildJsonObject {
        put("schema", REPORT_SCHEMA)
        putJsonObject("app") {
            put("version", context.appVersion)
            put("code", context.appCode)
            put("flavor", FLAVOR)
        }
        putJsonObject("device") {
            put("model", context.deviceModel)
            put("sdk", context.sdk)
        }
        put("failures", JsonArray(emptyList()))
        put("events", JsonArray(emptyList()))
        putJsonObject("wake") {
            put("phrase", context.phrase)
            put("model_version", context.modelVersion)
            put("sensitivity", context.sensitivity)
            put("listening_s", counts.listeningMs / MS_PER_SECOND)
            put("triggers", counts.triggers)
            put("false_triggers", counts.falseTriggers)
            put("overruns", counts.overruns)
            put("barge_in_triggers", counts.bargeInTriggers)
            put("barge_in_false_triggers", counts.bargeInFalseTriggers)
            put("period_start_ms", periodStartMs)
            put("period_end_ms", periodEndMs)
            putJsonArray("events") {
                events.forEach { e ->
                    addJsonObject {
                        put("at_ms", e.atMs)
                        put("score", e.score.toDouble())
                        put("voiced_ms", e.voicedMs)
                        put("rec_s", e.recS)
                        put("outcome", e.outcome)
                    }
                }
            }
        }
    }
    return body.toString()
}

/** Uploads the pending counts; whatever the server did not confirm stays for the next try. */
class WakeReporter(
    private val store: WakeCountStore,
    private val api: PhoneApi,
    private val context: () -> ReportContext,
    private val clock: () -> Long = System::currentTimeMillis,
) {
    /** True when something was uploaded. */
    suspend fun flush(): Boolean {
        val counts = store.pending()
        val events = store.pendingEvents()
        if (counts.isEmpty && events.isEmpty()) return false
        api.uploadReport(wakeReportBody(context(), counts, store.periodStartMs(), clock(), events))
        store.settle(counts)
        store.settleEvents(events.size)
        return true
    }
}
