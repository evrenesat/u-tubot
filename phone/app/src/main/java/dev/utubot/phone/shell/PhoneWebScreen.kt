package dev.utubot.phone.shell

import android.Manifest
import android.annotation.SuppressLint
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.net.ConnectivityManager
import android.net.Network
import android.net.Uri
import android.os.Build
import android.util.Log
import android.view.ViewGroup
import android.webkit.CookieManager
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.content.ContextCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.swiperefreshlayout.widget.SwipeRefreshLayout
import dev.utubot.phone.BuildConfig
import dev.utubot.phone.data.Pairing
import dev.utubot.phone.net.UtubotApi
import dev.utubot.phone.state.errorLine
import dev.utubot.phone.ui.ThemeMode
import dev.utubot.phone.ui.childCanScrollUp
import androidx.webkit.WebSettingsCompat
import androidx.webkit.WebViewFeature
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import dev.utubot.phone.update.UPDATE_PREFS
import dev.utubot.phone.update.UpdateHub
import dev.utubot.phone.voice.DEFAULT_SEND_AFTER_S
import dev.utubot.phone.voice.PAUSE_REASON_PAGE
import dev.utubot.phone.voice.MicStatus
import dev.utubot.phone.voice.VoiceError
import dev.utubot.phone.voice.PlaybackGate
import dev.utubot.phone.voice.SpokenDetail
import dev.utubot.phone.voice.SpokenText
import dev.utubot.phone.voice.TtsHolder
import dev.utubot.phone.voice.VoiceHub
import dev.utubot.phone.voice.VoiceState
import dev.utubot.phone.voice.VoiceStatus
import dev.utubot.phone.voice.WakeAction
import dev.utubot.phone.voice.WakeMode
import java.time.ZoneId
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

private const val HTTP_UNAUTHORIZED = 401
private const val HTTP_FORBIDDEN = 403
private const val ERROR_AUTO_HIDE_MS = 6_000L
private const val PERMISSION_ERROR_ID = -1L
private const val SHELL_LOG_TAG = "UtubotShell"
private const val RENDERER_GONE_ERROR = "The page stopped and could not be restored."
private const val CRASH_RENDERER_URL = "chrome://crash"

@SuppressLint("SetJavaScriptEnabled")
@Composable
fun PhoneWebScreen(
    pairing: Pairing,
    voice: VoiceStatus,
    voiceError: VoiceError?,
    spokenDetail: SpokenDetail,
    sendAfterS: Int,
    listensInBackground: Boolean,
    onMic: () -> Unit,
    themeMode: ThemeMode,
    onTranscript: () -> Unit,
    onSettings: () -> Unit,
    chromeVisible: Boolean,
    standOn: Boolean = false,
    onStandExit: () -> Unit = { },
    onStand: () -> Unit = { },
    wakeMode: WakeMode = WakeMode.On,
    onWakeAction: (WakeAction) -> Unit = { },
) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val server = remember(pairing.server) { UtubotApi.parseBaseUrl(pairing.server)!! }
    val api = remember(pairing) { UtubotApi(server, pairing.token) }
    var error by remember { mutableStateOf<String?>(null) }
    var canGoBack by remember { mutableStateOf(false) }
    var permissionDenied by remember { mutableStateOf(false) }
    var pending by remember { mutableStateOf<(() -> Unit)?>(null) }
    val holder = remember(pairing) { ShellHolder() }
    holder.theme = themeMode
    holder.spokenDetail = spokenDetail
    holder.sendAfterS = sendAfterS
    holder.standOn = standOn
    val currentVoice by rememberUpdatedStateOf(voice)
    val currentWakeMode by rememberUpdatedStateOf(wakeMode)

    val permissions = rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { granted ->
        val allowed = granted[Manifest.permission.RECORD_AUDIO] == true
        permissionDenied = !allowed
        if (allowed) pending?.invoke()
        pending = null
    }
    val withMic = { action: () -> Unit ->
        val granted = ContextCompat.checkSelfPermission(context, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED
        if (granted) {
            permissionDenied = false
            action()
        } else {
            pending = action
            UpdateHub.markNotificationsRequestedForMic(
                context.getSharedPreferences(UPDATE_PREFS, Context.MODE_PRIVATE),
                Build.VERSION.SDK_INT,
            )
            permissions.launch(arrayOf(Manifest.permission.RECORD_AUDIO, Manifest.permission.POST_NOTIFICATIONS))
        }
    }

    var signInFailed by remember { mutableStateOf<String?>(null) }

    fun signIn() {
        error = null
        scope.launch { holder.signIn(scope, api, server) { signInFailed = it } }
    }

    var recovery by remember { mutableStateOf(RecoveryState()) }
    var generation by remember { mutableStateOf(0) }
    var retryPlanned by remember { mutableStateOf(false) }
    val retryJob = remember { mutableStateOf<Job?>(null) }

    fun loadPage() {
        if (holder.webView == null) generation += 1 else signIn()
    }

    fun deliver(spoken: SpokenText) {
        holder.port.transcript(spoken.text, spoken.onset, spoken.language)
        onTranscript()
    }

    fun handle(event: RecoveryEvent) {
        val (next, action) = recover(recovery, event)
        recovery = next
        Log.i(SHELL_LOG_TAG, "shell: $event -> $action failures=${next.failures}")
        retryJob.value?.cancel()
        retryJob.value = null
        retryPlanned = false
        when (action) {
            RecoveryAction.Recreate -> generation += 1
            is RecoveryAction.RetryAfter -> {
                retryPlanned = true
                retryJob.value = scope.launch {
                    delay(action.ms)
                    handle(RecoveryEvent.RetryDue)
                }
            }
            RecoveryAction.RetryNow -> loadPage()
            RecoveryAction.GiveUp -> error = error ?: RENDERER_GONE_ERROR
            RecoveryAction.None -> Unit
        }
    }

    LaunchedEffect(signInFailed) {
        val message = signInFailed ?: return@LaunchedEffect
        signInFailed = null
        error = message
        handle(RecoveryEvent.LoadError)
    }

    DisposableEffect(Unit) {
        val manager = context.getSystemService(ConnectivityManager::class.java)
        val callback = object : ConnectivityManager.NetworkCallback() {
            override fun onAvailable(network: Network) {
                scope.launch { handle(RecoveryEvent.NetworkBack) }
            }
        }
        runCatching { manager.registerDefaultNetworkCallback(callback) }
        onDispose { runCatching { manager.unregisterNetworkCallback(callback) } }
    }

    LaunchedEffect(voice.state) { holder.port.voiceState(voice.state) }
    LaunchedEffect(spokenDetail) { holder.port.spokenDetail(spokenDetail) }
    LaunchedEffect(sendAfterS) { holder.port.sendAfter(sendAfterS) }
    LaunchedEffect(standOn) { holder.port.stand(standOn) }
    // The service asleep: the page stops its long poll, so the radio rests while nothing listens.
    val sleeping by VoiceHub.sleeping.collectAsState()
    LaunchedEffect(sleeping) { holder.webView?.runWebAction(if (sleeping) WebAction.Pause else WebAction.Resume) }
    LaunchedEffect(voice.elapsedS, voice.state) {
        if (voice.state == VoiceState.Recording) holder.port.level(VoiceHub.level.value, voice.elapsedS)
    }
    LaunchedEffect(Unit) {
        VoiceHub.level.collect { step ->
            val status = VoiceHub.status.value
            if (status.state == VoiceState.Recording) holder.port.level(step, status.elapsedS)
        }
    }
    DisposableEffect(holder) {
        if (BuildConfig.DEBUG) ShellHolder.current = holder
        VoiceHub.stopPage = { holder.port.stopPlayback() }
        VoiceHub.duckPage = { on -> holder.port.duck(on) }
        onDispose {
            ShellHolder.current = null
            VoiceHub.stopPage = null
            VoiceHub.duckPage = null
            VoiceHub.playback.end(PlaybackGate.PAGE)
            VoiceHub.resume(PAUSE_REASON_PAGE)
        }
    }
    DisposableEffect(Unit) {
        VoiceHub.pageAttached = true
        onDispose { VoiceHub.pageAttached = false }
    }
    LaunchedEffect(pairing) {
        VoiceHub.transcripts.collect { deliver(it) }
    }
    LaunchedEffect(themeMode) { holder.reloadForTheme() }
    LaunchedEffect(spokenDetail) { holder.reloadForSpoken() }
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    DisposableEffect(lifecycle, holder, listensInBackground) {
        val observer = LifecycleEventObserver { _, event ->
            val shellEvent = when (event) {
                Lifecycle.Event.ON_START -> ShellEvent.Start
                Lifecycle.Event.ON_STOP -> ShellEvent.Stop
                else -> null
            } ?: return@LifecycleEventObserver
            holder.webView?.runWebAction(webAction(shellEvent, listensInBackground))
        }
        lifecycle.addObserver(observer)
        onDispose { lifecycle.removeObserver(observer) }
    }

    // In the stand Back leaves the stand (the shell's own handler), so the page's history never takes the first press.
    BackHandler(enabled = canGoBack && !standOn) { holder.webView?.goBack() }

    Box(Modifier.fillMaxSize()) {
        key(generation) {
            AndroidView(
                modifier = Modifier.fillMaxSize(),
                factory = { ctx ->
                    val web = WebView(ctx)
                    val refresh = SwipeRefreshLayout(ctx)
                    refresh.addView(web, ViewGroup.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))
                    holder.webView = web
                    holder.port = PagePort { script -> web.post { web.evaluateJavascript(script, null) } }
                    configure(web)
                    web.addJavascriptInterface(
                        NativeBridge(
                            trusted = { sameOrigin(holder.currentUrl, server) },
                            speaker = TtsHolder.get(ctx),
                            scope = scope,
                            canSpeak = { holder.spokenDetail != SpokenDetail.Off },
                            onStartVoice = { withMic(onMic) },
                            state = { currentVoice.state },
                            gate = VoiceHub.playback,
                            onCancelVoice = { VoiceHub.loop?.cancelPrompt() },
                            phrase = { VoiceHub.status.value.wakePhrase },
                            onSpoke = { VoiceHub.loop?.spoke(it) },
                            onStandExit = onStandExit,
                            mode = { currentWakeMode },
                        ),
                        BRIDGE_NAME,
                    )
                    web.webViewClient = holder.client(scope, api, server, refresh, { canGoBack = it }, { error = it }, ctx) { handle(it) }
                    refresh.setOnChildScrollUpCallback { _, _ -> childCanScrollUp(web.canScrollVertically(-1)) }
                    refresh.setOnRefreshListener {
                        if (error != null) signIn() else web.reload()
                    }
                    signIn()
                    refresh
                },
                onRelease = { refresh -> holder.release(ownedWebView(refresh)) },
            )
        }
        val errorLine = if (permissionDenied) VoiceError(PERMISSION_ERROR_ID, "Microphone permission is needed.") else voiceError
        var dismissed by remember { mutableStateOf<Long?>(null) }
        LaunchedEffect(errorLine?.id) {
            if (errorLine != null) {
                delay(ERROR_AUTO_HIDE_MS)
                dismissed = errorLine.id
            }
        }
        val shownError = errorLine?.takeIf { it.id != dismissed }?.message
        val mic by VoiceHub.mic.collectAsState()
        if (chromeVisible) {
            ShellChrome(
                mic = mic,
                wakeMode = wakeMode,
                zone = ZoneId.systemDefault(),
                errorText = shownError,
                onSettings = onSettings,
                onDismissError = { dismissed = errorLine?.id },
                onWakeAction = onWakeAction,
                onStand = onStand,
            )
        }
        error?.let { message ->
            ShellError(
                message = message,
                voiceState = voice.state,
                retrying = retryPlanned,
                onRetry = { loadPage() },
                onSettings = onSettings,
                onMic = { withMic(onMic) },
                stand = standOn,
                standFailures = recovery.failures,
            )
        }
    }
}

@Composable
private fun <T> rememberUpdatedStateOf(value: T) = androidx.compose.runtime.rememberUpdatedState(value)

/** The WebView inside the released SwipeRefreshLayout, if it still has one. */
private fun ownedWebView(refresh: SwipeRefreshLayout): WebView? {
    for (i in 0 until refresh.childCount) {
        val child = refresh.getChildAt(i)
        if (child is WebView) return child
    }
    return null
}

/** True when [released] — the WebView of the node being released — is still the WebView the holder owns.
 *  Identity only: a node released after a recreate (renderer kill, GiveUp → Retry) must never destroy the
 *  holder's fresh WebView, whatever order Compose applies the factory and the onRelease in. */
internal fun isCurrentWebView(current: Any?, released: Any?): Boolean = current != null && current === released

private fun WebView.runWebAction(action: WebAction) {
    when (action) {
        WebAction.Resume -> { onResume(); resumeTimers() }
        WebAction.Pause -> { onPause(); pauseTimers() }
        WebAction.Destroy, WebAction.None -> Unit
    }
}

/** Holds the WebView, current URL and sign-in bookkeeping outside of recomposition. */
internal class ShellHolder {
    var webView: WebView? = null
    var port: PagePort = PagePort { }
    @Volatile var currentUrl: String? = null
    var theme: ThemeMode = ThemeMode.Auto
    var spokenDetail: SpokenDetail = SpokenDetail.DEFAULT
    var sendAfterS: Int = DEFAULT_SEND_AFTER_S
    var standOn: Boolean = false
    private var loadedTheme: ThemeMode? = null
    private var loadedSpoken: SpokenDetail? = null
    private var reloginTried = false

    suspend fun signIn(scope: CoroutineScope, api: UtubotApi, server: okhttp3.HttpUrl, fail: (String) -> Unit) {
        try {
            val cookies = api.webSession()
            val manager = CookieManager.getInstance()
            cookies.forEach { manager.setCookie(server.toString(), it) }
            manager.flush()
            loadedTheme = theme
            loadedSpoken = spokenDetail
            webView?.loadUrl(phoneUrl(server, theme, spokenDetail).toString())
        } catch (e: Exception) {
            fail(errorLine(e))
        }
    }

    /** The screen is gone: the page stops, loses the bridge and is torn down — but only while the holder still
     *  owns the released node's WebView. After a recreate the old node is released once the fresh one may
     *  already exist, and destroying "whatever the holder points at" would then kill the new page. */
    fun release(released: WebView?) {
        val web = webView
        if (web == null || !isCurrentWebView(web, released)) return
        web.stopLoading()
        web.removeJavascriptInterface(BRIDGE_NAME)
        web.destroy()
        webView = null
    }

    /** Reloads with the new ?theme= or ?spoken= once the page was loaded with a different one. */
    fun reloadForTheme() {
        val loaded = loadedTheme ?: return
        val web = webView ?: return
        val url = currentUrl?.toHttpUrlOrNull() ?: return
        if (loaded == theme) return
        loadedTheme = theme
        web.loadUrl(url.newBuilder().setQueryParameter(THEME_QUERY, theme.param).build().toString())
    }

    /** Reloads with the new ?spoken= once the page was loaded with another level, so it starts with the level at once. */
    fun reloadForSpoken() {
        val loaded = loadedSpoken ?: return
        val web = webView ?: return
        val url = currentUrl?.toHttpUrlOrNull() ?: return
        if (loaded == spokenDetail) return
        loadedSpoken = spokenDetail
        web.loadUrl(url.newBuilder().setQueryParameter(SPOKEN_QUERY, spokenDetail.param).build().toString())
    }

    /** Kills the page's renderer on purpose (the debug extra of the stand soak); the shell's own recovery takes it from there. */
    fun crashRenderer() {
        webView?.loadUrl(CRASH_RENDERER_URL)
    }

    companion object {
        /** The holder of the page on screen while there is one, so the Activity's debug extras can reach the WebView; null when the page is gone. */
        @Volatile var current: ShellHolder? = null
    }

    fun client(
        scope: CoroutineScope,
        api: UtubotApi,
        server: okhttp3.HttpUrl,
        refresh: SwipeRefreshLayout,
        setCanGoBack: (Boolean) -> Unit,
        fail: (String) -> Unit,
        context: android.content.Context,
        onRecovery: (RecoveryEvent) -> Unit,
    ) = object : WebViewClient() {
        private fun expired() {
            if (reloginTried) {
                fail("The session expired and signing in again failed.")
                return
            }
            reloginTried = true
            scope.launch { signIn(scope, api, server, fail) }
        }

        override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
            if (sameOrigin(request.url.toString(), server)) return false
            runCatching { context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(request.url.toString())).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) }
            return true
        }

        override fun onPageStarted(view: WebView, url: String?, favicon: Bitmap?) {
            currentUrl = url
            VoiceHub.playback.end(PlaybackGate.PAGE)
            VoiceHub.resume(PAUSE_REASON_PAGE)
        }

        override fun doUpdateVisitedHistory(view: WebView, url: String?, isReload: Boolean) {
            currentUrl = url
            setCanGoBack(view.canGoBack())
        }

        override fun onPageFinished(view: WebView, url: String?) {
            currentUrl = url
            refresh.isRefreshing = false
            setCanGoBack(view.canGoBack())
            if (sameOrigin(url, server) && !isPhonePage(url, server)) {
                expired()
                return
            }
            reloginTried = false
            if (isPhonePage(url, server)) onRecovery(RecoveryEvent.Loaded)
            port.resend()
            port.voiceState(dev.utubot.phone.voice.VoiceHub.status.value.state)
            port.spokenDetail(spokenDetail)
            port.sendAfter(sendAfterS)
            port.stand(standOn)
        }

        override fun onRenderProcessGone(view: WebView, detail: android.webkit.RenderProcessGoneDetail): Boolean {
            VoiceHub.playback.end(PlaybackGate.PAGE)
            this@ShellHolder.webView = null
            view.destroy()
            onRecovery(RecoveryEvent.RendererGone)
            return true
        }

        override fun onReceivedError(view: WebView, request: WebResourceRequest, error: WebResourceError) {
            if (request.isForMainFrame) {
                refresh.isRefreshing = false
                fail("${error.description}. Check the connection and the server.")
                onRecovery(RecoveryEvent.LoadError)
            }
        }

        override fun onReceivedHttpError(view: WebView, request: WebResourceRequest, errorResponse: WebResourceResponse) {
            if (!request.isForMainFrame) return
            refresh.isRefreshing = false
            when (errorResponse.statusCode) {
                HTTP_UNAUTHORIZED, HTTP_FORBIDDEN -> expired()
                else -> {
                    fail("The server answered HTTP ${errorResponse.statusCode}.")
                    onRecovery(RecoveryEvent.LoadError)
                }
            }
        }
    }
}

@SuppressLint("SetJavaScriptEnabled")
private fun configure(web: WebView) {
    web.settings.apply {
        javaScriptEnabled = true
        domStorageEnabled = true
        mediaPlaybackRequiresUserGesture = false
        allowFileAccess = false
        allowContentAccess = false
        mixedContentMode = WebSettings.MIXED_CONTENT_NEVER_ALLOW
    }
    if (WebViewFeature.isFeatureSupported(WebViewFeature.ALGORITHMIC_DARKENING)) {
        WebSettingsCompat.setAlgorithmicDarkeningAllowed(web.settings, false)
    }
    CookieManager.getInstance().apply {
        setAcceptCookie(true)
        setAcceptThirdPartyCookies(web, false)
    }
}
