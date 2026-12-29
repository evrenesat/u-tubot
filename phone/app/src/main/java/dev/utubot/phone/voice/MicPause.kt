package dev.utubot.phone.voice

import android.media.AudioManager
import android.media.AudioRecordingConfiguration
import android.os.Build
import android.util.Log
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import java.io.IOException

const val PAUSE_REASON_PAGE = "page"
const val PAUSE_REASON_OTHER_APP = "other-app"

/** A recording of another app must last this long before our capture gives the microphone up, and its end this long before we take it back. */
const val OTHER_APP_DEBOUNCE_MS = 2_000L

/** At most one pause or resume in this window; a resume therefore also starts a cool-down before the next pause. */
const val MIC_TRANSITION_GAP_MS = 10_000L

/** How often a pending pause or resume is checked again while the debounce or the gap runs. */
private const val RECHECK_MS = 250L

/** The first retry after the microphone could not be opened; each further retry waits twice as long, up to [RETRY_MAX_MS]. */
const val RETRY_FIRST_MS = 2_000L
const val RETRY_MAX_MS = 30_000L
private const val MAX_DOUBLINGS = 10

fun retryDelayMs(attempt: Int): Long = minOf(RETRY_FIRST_MS shl attempt.coerceIn(0, MAX_DOUBLINGS), RETRY_MAX_MS)

enum class MicPauseAction { None, Pause, Resume }

/** The policy's answer for one look: [suppressed] is true when a due transition waited for the [MIC_TRANSITION_GAP_MS] gap. */
data class MicPauseDecision(val action: MicPauseAction, val suppressed: Boolean = false)

/**
 * Decides when our capture gives the microphone up for another app. Only recordings by another client count: a recording whose
 * session id is one of ours is ignored. A pause needs another client recording for [OTHER_APP_DEBOUNCE_MS]; a resume needs the
 * microphone free of them for the same time; and at most one transition happens per [MIC_TRANSITION_GAP_MS]. Disabled, it never acts.
 */
class MicPausePolicy(private val enabled: Boolean) {
    /** True after a pause this policy asked for and until its resume. */
    var paused: Boolean = false
        private set

    private var busySince: Long? = null
    private var freeSince: Long? = null
    private var lastTransition: Long? = null
    private var warned = false

    /** True while a transition is due but waits for its debounce or the gap: the owner keeps checking until it is decided. */
    val pending: Boolean get() = enabled && (if (paused) freeSince != null else busySince != null)

    /** [sessionIds] are the audio session ids of every recording the device reports; [own] are ours. */
    fun evaluate(sessionIds: List<Int>, own: Set<Int>, now: Long): MicPauseDecision {
        if (!enabled) return MicPauseDecision(MicPauseAction.None)
        val foreign = sessionIds.any { it !in own }
        if (foreign) {
            freeSince = null
            busySince = busySince ?: now
        } else {
            busySince = null
            if (paused) freeSince = freeSince ?: now
        }
        val due = when {
            !paused && foreign && busySince.elapsedAt(now) >= OTHER_APP_DEBOUNCE_MS -> MicPauseAction.Pause
            paused && !foreign && freeSince.elapsedAt(now) >= OTHER_APP_DEBOUNCE_MS -> MicPauseAction.Resume
            else -> MicPauseAction.None
        }
        if (due == MicPauseAction.None) {
            warned = false
            return MicPauseDecision(MicPauseAction.None)
        }
        val last = lastTransition
        if (last != null && now - last < MIC_TRANSITION_GAP_MS) {
            val first = !warned
            warned = true
            return MicPauseDecision(MicPauseAction.None, suppressed = first)
        }
        paused = due == MicPauseAction.Pause
        lastTransition = now
        busySince = null
        freeSince = null
        warned = false
        return MicPauseDecision(due)
    }

    private fun Long?.elapsedAt(now: Long): Long = if (this == null) -1L else now - this
}

/** The times the microphone was given up, so the self-check can count the pauses of the last minute. */
class PauseLedger(private val clock: () -> Long = System::currentTimeMillis) {
    private val times = ArrayDeque<Long>()

    @Synchronized
    fun record() {
        val now = clock()
        times.addLast(now)
        while (times.isNotEmpty() && now - times.first() > LEDGER_KEEP_MS) times.removeFirst()
    }

    @Synchronized
    fun countSince(windowMs: Long): Int {
        val now = clock()
        return times.count { now - it <= windowMs }
    }

    private companion object {
        const val LEDGER_KEEP_MS = 60_000L
    }
}

/**
 * Runs [register] and, once, [unregister]. A call that the framework refuses (a callback that is not registered, or a stop before a
 * start) is logged and dropped; it never throws into the voice service.
 */
class GuardedRegistration(
    private val register: () -> Unit,
    private val unregister: () -> Unit,
    private val log: (String) -> Unit = { Log.w(LOG_TAG, it) },
) {
    private var active = false

    @Synchronized
    fun start(): Boolean {
        if (active) return true
        return try {
            register()
            active = true
            true
        } catch (e: RuntimeException) {
            log("Registration not started: ${e.message}")
            false
        }
    }

    @Synchronized
    fun stop() {
        if (!active) return
        active = false
        try {
            unregister()
        } catch (e: RuntimeException) {
            log("Registration not removed: ${e.message}")
        }
    }
}

/**
 * Follows [paused] (the hub's pause state): on pause the loop rests in Idle and the capture releases the microphone; on resume the
 * capture opens it again, and while the microphone is still taken it retries with [retryDelayMs] back-off. Changes are serialised.
 * A start while already paused releases the microphone at once.
 */
class MicPauseControl(
    private val scope: CoroutineScope,
    private val capture: PausableCapture,
    private val paused: StateFlow<Boolean>,
    private val onPausedChanged: (Boolean) -> Unit,
) {
    private val lock = Mutex()
    private var collector: Job? = null
    private var job: Job? = null

    /** Follows [paused] from its current value: a resume is only ever a release of an earlier pause, so a fresh start does nothing. */
    fun start() {
        if (collector != null) return
        var previous = paused.value
        if (previous) change(true)
        collector = scope.launch {
            paused.collect { on ->
                if (on == previous) return@collect
                previous = on
                change(on)
            }
        }
    }

    fun stop() {
        collector?.cancel()
        job?.cancel()
        collector = null
        job = null
    }

    private fun change(on: Boolean) {
        job?.cancel()
        job = scope.launch { lock.withLock { if (on) pauseNow() else resumeNow() } }
    }

    private fun pauseNow() {
        onPausedChanged(true)
        capture.pause()
    }

    private suspend fun resumeNow() {
        var attempt = 0
        while (true) {
            try {
                capture.resume()
                onPausedChanged(false)
                return
            } catch (e: IOException) {
                delay(retryDelayMs(attempt++))
            }
        }
    }
}

/**
 * Watches the recordings of the whole device and pauses [onBusy] / resumes [onFree] through [policy]. Our own recordings are
 * recognised by [ownSessionIds]. Only exists while the setting is on.
 */
class OtherAppRecording(
    private val scope: CoroutineScope,
    private val enabled: () -> Boolean,
    private val ownSessionIds: () -> Set<Int>,
    private val policy: MicPausePolicy,
    private val now: () -> Long,
    private val onBusy: () -> Unit,
    private val onFree: () -> Unit,
    private val log: (String) -> Unit = { Log.w(LOG_TAG, it) },
    private val playing: () -> Boolean = { false },
) : AudioManager.AudioRecordingCallback() {
    private var lastSessions: List<Int> = emptyList()
    private val filter = RecordingFilter()
    private var recheck: Job? = null

    override fun onRecordingConfigChanged(configs: MutableList<AudioRecordingConfiguration>) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.Q || !enabled()) return
        val infos = configs.map { RecordingInfo(it.clientAudioSessionId, it.clientAudioSource) }
        look(filter.counting(infos, playing()))
    }

    @Synchronized
    private fun look(sessions: List<Int>) {
        if (!enabled()) return
        lastSessions = sessions
        val own = ownSessionIds()
        val decision = policy.evaluate(sessions, own, now())
        if (decision.suppressed) log("mic release: transition held, at most one pause or resume per ${MIC_TRANSITION_GAP_MS / 1000} s")
        when (decision.action) {
            MicPauseAction.Pause -> {
                val foreign = sessions.firstOrNull { it !in own }
                val source = foreign?.let { filter.sourceOf(it) }?.toString() ?: "?"
                log("mic release: another app records (source=$source), pausing our capture")
                onBusy()
            }
            MicPauseAction.Resume -> {
                log("mic release: another app stopped recording, resuming our capture")
                onFree()
            }
            MicPauseAction.None -> Unit
        }
        if (policy.pending && recheck?.isActive != true) {
            recheck = scope.launch {
                while (true) {
                    delay(RECHECK_MS)
                    look(lastSessionsSnapshot())
                    if (!policy.pending) break
                }
            }
        }
    }

    @Synchronized
    private fun lastSessionsSnapshot(): List<Int> = lastSessions

    @Synchronized
    fun stop() {
        recheck?.cancel()
        recheck = null
    }
}
