package dev.utubot.phone.voice

import android.media.AudioManager
import android.media.AudioRecordingConfiguration
import android.os.Build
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

/** How long another app must stop recording before ours opens the microphone again. */
const val OTHER_APP_RESUME_MS = 2_000L

/** The first retry after the microphone could not be opened; each further retry waits twice as long, up to [RETRY_MAX_MS]. */
const val RETRY_FIRST_MS = 2_000L
const val RETRY_MAX_MS = 30_000L
private const val MAX_DOUBLINGS = 10

fun retryDelayMs(attempt: Int): Long = minOf(RETRY_FIRST_MS shl attempt.coerceIn(0, MAX_DOUBLINGS), RETRY_MAX_MS)

/** True when another client holds the microphone: more recording configurations than ours, or ours was silenced for a call or another app. */
fun micTakenByOthers(configurations: Int, ownRecording: Boolean, anySilenced: Boolean): Boolean =
    configurations > (if (ownRecording) 1 else 0) || anySilenced

/**
 * Follows [paused] (the hub's pause state): on pause the loop rests in Idle and the capture releases the microphone; on resume the
 * capture opens it again, and while the microphone is still taken it retries with [retryDelayMs] back-off. Changes are serialised.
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
        collector = scope.launch {
            paused.collect { on ->
                if (on == previous) return@collect
                previous = on
                job?.cancel()
                job = scope.launch { lock.withLock { if (on) pauseNow() else resumeNow() } }
            }
        }
    }

    fun stop() {
        collector?.cancel()
        job?.cancel()
        collector = null
        job = null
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
 * Watches the recordings of the whole device. [onBusy] when another client records (or ours is silenced), [onFree] after the
 * microphone has been free of other clients for [OTHER_APP_RESUME_MS].
 */
class OtherAppRecording(
    private val scope: CoroutineScope,
    private val ownOpen: () -> Boolean,
    private val onBusy: () -> Unit,
    private val onFree: () -> Unit,
) : AudioManager.AudioRecordingCallback() {
    @Volatile private var free: Job? = null

    override fun onRecordingConfigChanged(configs: MutableList<AudioRecordingConfiguration>) {
        val silenced = Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q && configs.any { it.isClientSilenced }
        if (micTakenByOthers(configs.size, ownOpen(), silenced)) {
            free?.cancel()
            onBusy()
        } else if (free?.isActive != true) {
            free = scope.launch {
                delay(OTHER_APP_RESUME_MS)
                onFree()
            }
        }
    }
}
