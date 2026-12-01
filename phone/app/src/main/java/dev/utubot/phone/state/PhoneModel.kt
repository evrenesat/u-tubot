package dev.utubot.phone.state

import dev.utubot.phone.data.Pairing
import dev.utubot.phone.model.Ask
import dev.utubot.phone.model.ScreenState
import dev.utubot.phone.net.ApiException
import dev.utubot.phone.net.PhoneApi
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch

data class PhoneUi(
    val screen: ScreenState? = null,
    val frame: ByteArray? = null,
    val frameSerial: Int = 0,
    val asks: List<Ask> = emptyList(),
    val askFrames: Map<String, ByteArray> = emptyMap(),
    val asking: Boolean = false,
    val error: String? = null,
)

const val SCREEN_WAIT_MS = 25_000
private const val ASK_POLL_MS = 3_000L
private const val ASK_POLL_LIMIT_MS = 10 * 60_000L
private const val FRAME_EVERY_MS = 5_000L
const val MIN_SCREEN_POLL_MS = 1_000L
const val ASK_FRAMES_KEPT = 20

class PhoneModel(
    private val scope: CoroutineScope,
    private val apiFor: (Pairing) -> PhoneApi,
    private val now: () -> Long = { System.currentTimeMillis() },
) {
    private val state = MutableStateFlow(PhoneUi())
    val ui: StateFlow<PhoneUi> = state.asStateFlow()

    private var pairing: Pairing? = null
    private var api: PhoneApi? = null
    private var screenJob: Job? = null
    private var askJob: Job? = null
    private var lastFrameAt: Long? = null
    private var lastShown: ScreenState? = null
    private var lastRev: Int? = null

    fun setAsks(saved: List<Ask>) {
        state.value = state.value.copy(asks = mergeAsks(state.value.asks, saved))
    }

    fun addAsk(ask: Ask) {
        state.value = state.value.copy(asks = mergeAsks(state.value.asks, listOf(ask)))
        if (api != null && askJob?.isActive != true) askJob = scope.launch { pollAsks() }
    }

    fun connect(value: Pairing) {
        pairing = value
        api = apiFor(value)
        state.value = PhoneUi(asks = state.value.asks)
        lastShown = null
        lastFrameAt = null
    }

    fun disconnect() {
        stop()
        pairing = null
        api = null
        state.value = PhoneUi()
    }

        fun resume() {
        if (api == null) return
        if (screenJob?.isActive != true) screenJob = scope.launch { pollScreen() }
        if (askJob?.isActive != true) askJob = scope.launch { pollAsks() }
    }

    fun pause() {
        stop()
    }

    private fun stop() {
        screenJob?.cancel()
        askJob?.cancel()
        screenJob = null
        askJob = null
    }

    fun ask(question: String, onSent: () -> Unit = {}) {
        val client = api ?: return
        val text = question.trim()
        scope.launch {
            state.value = state.value.copy(asking = true, error = null)
            try {
                val created = client.ask(text)
                val queued = Ask(id = created.id, question = text, status = created.status ?: "queued")
                state.value = state.value.copy(asks = mergeAsks(state.value.asks, listOf(queued)))
                onSent()
                if (askJob?.isActive != true) askJob = scope.launch { pollAsks() }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                state.value = state.value.copy(error = errorLine(e))
            } finally {
                state.value = state.value.copy(asking = false)
            }
        }
    }

    private suspend fun pollScreen() {
        var failures = 0
        while (true) {
            val client = api ?: return
            val started = now()
            try {
                val view = client.screen(waitMs = SCREEN_WAIT_MS, have = lastRev)
                lastRev = view.rev
                failures = 0
                val screen = view.state
                if (screen != null) {
                    val changed = screen.withoutPosition() != lastShown?.withoutPosition()
                    lastShown = screen
                    state.value = state.value.copy(screen = screen, error = null)
                    val since = lastFrameAt?.let { now() - it } ?: Long.MAX_VALUE
                    if (shouldRefreshFrame(changed, screen.playing, since)) refreshFrame(client)
                } else {
                    state.value = state.value.copy(screen = null, error = null)
                }
                val elapsed = now() - started
                if (elapsed < MIN_SCREEN_POLL_MS) delay(MIN_SCREEN_POLL_MS - elapsed)
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                failures++
                state.value = state.value.copy(error = errorLine(e))
                if (e is ApiException && e.status == 401) return
                delay(backoffMs(failures))
            }
        }
    }

    private fun ScreenState.withoutPosition(): ScreenState = copy(positionS = null)

    private suspend fun refreshFrame(client: PhoneApi) {
        lastFrameAt = now()
        try {
            val bytes = client.frame() ?: return
            state.value = state.value.copy(frame = bytes, frameSerial = state.value.frameSerial + 1)
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            state.value = state.value.copy(error = errorLine(e))
        }
    }

    private suspend fun pollAsks() {
        val client = api ?: return
        val started = now()
        while (true) {
            try {
                val fresh = client.asks()
                val merged = mergeAsks(state.value.asks, fresh)
                state.value = state.value.copy(asks = merged, askFrames = keptFrames(merged, state.value.askFrames))
                fetchAskFrames(client, fresh)
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                state.value = state.value.copy(error = errorLine(e))
                if (e is ApiException && e.status == 401) return
            }
            if (!hasOpenAsk(state.value.asks)) return
            if (now() - started >= ASK_POLL_LIMIT_MS) {
                giveUpOpenAsks()
                return
            }
            delay(ASK_POLL_MS)
        }
    }

    private fun giveUpOpenAsks() {
        val asks = state.value.asks.map {
            if (isOpen(it)) it.copy(status = "failed", error = "No answer from the server.") else it
        }
        state.value = state.value.copy(asks = asks)
    }

    private suspend fun fetchAskFrames(client: PhoneApi, asks: List<Ask>) {
        for (ask in asks.take(ASK_FRAMES_KEPT)) {
            val url = ask.frameUrl ?: continue
            if (state.value.askFrames.containsKey(ask.id)) continue
            val bytes = client.frameUrl(url) ?: continue
            val frames = state.value.askFrames + (ask.id to bytes)
            state.value = state.value.copy(askFrames = keptFrames(state.value.asks, frames))
        }
    }

    private fun keptFrames(asks: List<Ask>, frames: Map<String, ByteArray>): Map<String, ByteArray> {
        val kept = asks.take(ASK_FRAMES_KEPT).map { it.id }.toSet()
        return frames.filterKeys { it in kept }
    }
}
