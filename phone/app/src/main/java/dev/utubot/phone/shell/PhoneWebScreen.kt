package dev.utubot.phone.shell

import android.Manifest
import android.annotation.SuppressLint
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.net.Uri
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
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.content.ContextCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.swiperefreshlayout.widget.SwipeRefreshLayout
import dev.utubot.phone.data.Pairing
import dev.utubot.phone.net.UtubotApi
import dev.utubot.phone.state.errorLine
import dev.utubot.phone.ui.MIC_SIZE
import dev.utubot.phone.ui.MicButton
import dev.utubot.phone.ui.ThemeMode
import dev.utubot.phone.ui.childCanScrollUp
import androidx.webkit.WebSettingsCompat
import androidx.webkit.WebViewFeature
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import dev.utubot.phone.voice.PAUSE_REASON_PAGE
import dev.utubot.phone.voice.MicStatus
import dev.utubot.phone.voice.VoiceError
import dev.utubot.phone.voice.PlaybackGate
import dev.utubot.phone.voice.SpokenDetail
import dev.utubot.phone.voice.TtsHolder
import dev.utubot.phone.voice.VoiceHub
import dev.utubot.phone.voice.VoiceState
import dev.utubot.phone.voice.VoiceStatus
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

private const val HTTP_UNAUTHORIZED = 401
private const val HTTP_FORBIDDEN = 403
private const val ERROR_AUTO_HIDE_MS = 6_000L
private const val PERMISSION_ERROR_ID = -1L

@SuppressLint("SetJavaScriptEnabled")
@Composable
fun PhoneWebScreen(
    pairing: Pairing,
    voice: VoiceStatus,
    voiceError: VoiceError?,
    spokenDetail: SpokenDetail,
    listensInBackground: Boolean,
    onMic: () -> Unit,
    themeMode: ThemeMode,
    onTranscript: () -> Unit,
    onSettings: () -> Unit,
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
    val currentVoice by rememberUpdatedStateOf(voice)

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
            permissions.launch(arrayOf(Manifest.permission.RECORD_AUDIO, Manifest.permission.POST_NOTIFICATIONS))
        }
    }

    fun signIn() {
        error = null
        scope.launch { holder.signIn(scope, api, server) { error = it } }
    }

    LaunchedEffect(voice.state) { holder.port.voiceState(voice.state) }
    LaunchedEffect(spokenDetail) { holder.port.spokenDetail(spokenDetail) }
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
        VoiceHub.stopPage = { holder.port.stopPlayback() }
        VoiceHub.duckPage = { on -> holder.port.duck(on) }
        onDispose {
            VoiceHub.stopPage = null
            VoiceHub.duckPage = null
            VoiceHub.playback.end(PlaybackGate.PAGE)
            VoiceHub.resume(PAUSE_REASON_PAGE)
        }
    }
    val lifecycleOwner = LocalLifecycleOwner.current
    DisposableEffect(lifecycleOwner, listensInBackground) {
        val observer = LifecycleEventObserver { _, event ->
            val shellEvent = when (event) {
                Lifecycle.Event.ON_START -> ShellEvent.Start
                Lifecycle.Event.ON_STOP -> ShellEvent.Stop
                else -> null
            }
            val web = holder.webView
            if (shellEvent != null && web != null) {
                when (webAction(shellEvent, listensInBackground)) {
                    WebAction.Resume -> { web.onResume(); web.resumeTimers() }
                    WebAction.Pause -> { web.onPause(); web.pauseTimers() }
                    else -> Unit
                }
            }
        }
        lifecycleOwner.lifecycle.addObserver(observer)
        onDispose { lifecycleOwner.lifecycle.removeObserver(observer) }
    }
    LaunchedEffect(pairing) {
        VoiceHub.transcripts.collect {
            holder.port.transcript(it)
            onTranscript()
        }
    }
    LaunchedEffect(themeMode) { holder.reloadForTheme() }

    BackHandler(enabled = canGoBack) { holder.webView?.goBack() }

    Box(Modifier.fillMaxSize()) {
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
                    ),
                    BRIDGE_NAME,
                )
                web.webViewClient = holder.client(scope, api, server, refresh, { canGoBack = it }, { error = it }, ctx)
                refresh.setOnChildScrollUpCallback { _, _ -> childCanScrollUp(web.canScrollVertically(-1)) }
                refresh.setOnRefreshListener {
                    if (error != null) signIn() else web.reload()
                }
                signIn()
                refresh
            },
            onRelease = {
                holder.webView?.let { web ->
                    web.stopLoading()
                    web.removeJavascriptInterface(BRIDGE_NAME)
                    web.destroy()
                    holder.webView = null
                }
            },
        )
        Row(
            modifier = Modifier.align(Alignment.TopEnd).padding(8.dp),
        ) {
            Surface(
                shape = CircleShape,
                color = MaterialTheme.colorScheme.surface.copy(alpha = 0.85f),
                modifier = Modifier.size(36.dp).clip(CircleShape).clickable(onClick = onSettings),
            ) { Box(contentAlignment = Alignment.Center) { Text("⚙") } }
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
        Surface(
            shape = RoundedCornerShape(16.dp),
            color = if (shownError != null) MaterialTheme.colorScheme.errorContainer else MaterialTheme.colorScheme.surfaceVariant.copy(alpha = 0.92f),
            modifier = Modifier.align(Alignment.TopStart).padding(start = 8.dp, top = 8.dp, end = 56.dp)
                .clip(RoundedCornerShape(16.dp)).clickable { dismissed = errorLine?.id },
        ) {
            Text(
                shownError ?: "Microphone: ${mic.label}",
                modifier = Modifier.padding(horizontal = 12.dp, vertical = 6.dp),
                style = MaterialTheme.typography.labelMedium,
                color = if (shownError != null) MaterialTheme.colorScheme.onErrorContainer else MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
        error?.let { message ->
            Surface(modifier = Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background) {
                Column(
                    modifier = Modifier.padding(24.dp),
                    verticalArrangement = Arrangement.Center,
                    horizontalAlignment = Alignment.CenterHorizontally,
                ) {
                    Text("Cannot load the page", style = MaterialTheme.typography.titleLarge)
                    Text(message, style = MaterialTheme.typography.bodyMedium, modifier = Modifier.padding(vertical = 12.dp))
                    Button(onClick = { signIn() }) { Text("Retry") }
                    Button(onClick = onSettings, modifier = Modifier.padding(top = 8.dp)) { Text("Settings") }
                    MicButton(voice.state) { withMic(onMic) }
                }
            }
        }
    }
}

@Composable
private fun <T> rememberUpdatedStateOf(value: T) = androidx.compose.runtime.rememberUpdatedState(value)

/** Holds the WebView, current URL and sign-in bookkeeping outside of recomposition. */
internal class ShellHolder {
    var webView: WebView? = null
    var port: PagePort = PagePort { }
    @Volatile var currentUrl: String? = null
    var theme: ThemeMode = ThemeMode.Auto
    var spokenDetail: SpokenDetail = SpokenDetail.DEFAULT
    private var loadedTheme: ThemeMode? = null
    private var reloginTried = false

    suspend fun signIn(scope: CoroutineScope, api: UtubotApi, server: okhttp3.HttpUrl, fail: (String) -> Unit) {
        try {
            val cookies = api.webSession()
            val manager = CookieManager.getInstance()
            cookies.forEach { manager.setCookie(server.toString(), it) }
            manager.flush()
            loadedTheme = theme
            webView?.loadUrl(phoneUrl(server, theme).toString())
        } catch (e: Exception) {
            fail(errorLine(e))
        }
    }

    /** Reloads with the new ?theme= once the page was loaded with a different one. */
    fun reloadForTheme() {
        val loaded = loadedTheme ?: return
        val web = webView ?: return
        val url = currentUrl?.toHttpUrlOrNull() ?: return
        if (loaded == theme) return
        loadedTheme = theme
        web.loadUrl(url.newBuilder().setQueryParameter(THEME_QUERY, theme.param).build().toString())
    }

    fun client(
        scope: CoroutineScope,
        api: UtubotApi,
        server: okhttp3.HttpUrl,
        refresh: SwipeRefreshLayout,
        setCanGoBack: (Boolean) -> Unit,
        fail: (String) -> Unit,
        context: android.content.Context,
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
            port.resend()
            port.voiceState(dev.utubot.phone.voice.VoiceHub.status.value.state)
            port.spokenDetail(spokenDetail)
        }

        override fun onRenderProcessGone(view: WebView, detail: android.webkit.RenderProcessGoneDetail): Boolean {
            VoiceHub.playback.end(PlaybackGate.PAGE)
            return false
        }

        override fun onReceivedError(view: WebView, request: WebResourceRequest, error: WebResourceError) {
            if (request.isForMainFrame) {
                refresh.isRefreshing = false
                fail("${error.description}. Check the connection and the server.")
            }
        }

        override fun onReceivedHttpError(view: WebView, request: WebResourceRequest, errorResponse: WebResourceResponse) {
            if (!request.isForMainFrame) return
            refresh.isRefreshing = false
            when (errorResponse.statusCode) {
                HTTP_UNAUTHORIZED, HTTP_FORBIDDEN -> expired()
                else -> fail("The server answered HTTP ${errorResponse.statusCode}.")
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
