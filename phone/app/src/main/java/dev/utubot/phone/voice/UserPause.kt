package dev.utubot.phone.voice

import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

/** How long a running owner pause waits between checks of the stored end. */
const val USER_PAUSE_SLICE_MS = 30_000L

/** How an open applies a stored pause: a future time holds it, a past time clears it, and wake off ignores it. */
enum class StoredPauseAction { Hold, ClearExpired, Ignore }

/** Off wins over a pause: while the wake word is off a stored future pause is neither held nor applied to a tap. */
fun storedPauseAction(wakeEnabled: Boolean, pausedUntilMs: Long, nowMs: Long): StoredPauseAction =
    when (wakeModeOf(wakeEnabled, pausedUntilMs, nowMs)) {
        is WakeMode.PausedUntil -> StoredPauseAction.Hold
        WakeMode.On -> if (pausedUntilMs != 0L) StoredPauseAction.ClearExpired else StoredPauseAction.Ignore
        WakeMode.Off -> if (pausedUntilMs != 0L && pausedUntilMs <= nowMs) StoredPauseAction.ClearExpired else StoredPauseAction.Ignore
    }

/** Where "resume now" goes: the running service takes the command, a stopped service clears the stored end directly. */
enum class ResumeNowRoute { SendToService, ClearStored }

fun resumeNowRoute(serviceRunning: Boolean): ResumeNowRoute =
    if (serviceRunning) ResumeNowRoute.SendToService else ResumeNowRoute.ClearStored

/**
 * Runs the owner's pause transitions one at a time in arrival order: hold, end early, clear an expired stored end and
 * release the timer without clearing its stored end. Every pause timer carries the id it started with, so an old end
 * can never cancel or clear a newer pause.
 */
class UserPauseCoordinator(
    private val scope: CoroutineScope,
    private val clock: () -> Long,
    private val readStored: suspend () -> Long,
    private val saveStored: suspend (Long) -> Unit,
    private val onPause: () -> Unit,
    private val onResume: () -> Unit,
    private val sliceMs: Long = USER_PAUSE_SLICE_MS,
) {
    private sealed interface Command {
        data class Hold(val until: Long, val done: CompletableDeferred<Unit>?) : Command
        data class Expire(val id: Long) : Command
        data class CheckStored(val done: CompletableDeferred<Unit>?) : Command
        data object Resume : Command
        data object ReleaseTimer : Command
        data class Barrier(val done: CompletableDeferred<Unit>) : Command
    }

    private val inbox = Channel<Command>(Channel.UNLIMITED)
    private var currentId = 0L
    private var timer: Job? = null

    init {
        scope.launch {
            for (command in inbox) handle(command)
        }
    }

    /** Starts a pause until [until] and saves its end; waits until the transition has run. */
    suspend fun holdAndWait(until: Long) {
        val done = CompletableDeferred<Unit>()
        inbox.send(Command.Hold(until, done))
        done.await()
    }

    /** Starts a pause until [until] and saves its end; the transition runs in arrival order. */
    fun hold(until: Long) {
        inbox.trySend(Command.Hold(until, null))
    }

    /** Ends the owner's pause now and clears the stored end. */
    fun resumeNow() {
        inbox.trySend(Command.Resume)
    }

    /** Clears a stored end whose time has passed, reading the store inside the transition so a newer pause is safe. */
    fun checkStored() {
        inbox.trySend(Command.CheckStored(null))
    }

    /** Clears an expired stored end and waits for it; a newer stored end is left alone. */
    suspend fun checkStoredAndWait() {
        val done = CompletableDeferred<Unit>()
        inbox.send(Command.CheckStored(done))
        done.await()
    }

    /** Cancels the pause timer without clearing its stored end (the service is shutting down or releasing the loop). */
    fun releaseTimer() {
        inbox.trySend(Command.ReleaseTimer)
    }

    /** Queues a marker behind everything already sent; completing it proves those transitions have run. */
    fun barrier(): CompletableDeferred<Unit> {
        val done = CompletableDeferred<Unit>()
        inbox.trySend(Command.Barrier(done))
        return done
    }

    private suspend fun handle(command: Command) {
        when (command) {
            is Command.Hold -> {
                cancelTimer()
                val id = currentId
                saveStored(command.until)
                onPause()
                timer = scope.launch { waitUntil(command.until, id) }
                command.done?.complete(Unit)
            }
            is Command.Expire -> {
                if (command.id != currentId) return
                cancelTimer()
                onResume()
                saveStored(0L)
            }
            is Command.CheckStored -> {
                val until = readStored()
                if (until != 0L && until <= clock()) {
                    cancelTimer()
                    onResume()
                    saveStored(0L)
                }
                command.done?.complete(Unit)
            }
            Command.Resume -> {
                cancelTimer()
                onResume()
                saveStored(0L)
            }
            Command.ReleaseTimer -> {
                cancelTimer()
                onResume()
            }
            is Command.Barrier -> command.done.complete(Unit)
        }
    }

    private fun cancelTimer() {
        timer?.cancel()
        timer = null
        currentId++
    }

    private suspend fun waitUntil(until: Long, id: Long) {
        while (true) {
            val remaining = remainingPauseMs(until, clock())
            if (remaining <= 0L) break
            delay(minOf(remaining, sliceMs))
        }
        inbox.send(Command.Expire(id))
    }
}
