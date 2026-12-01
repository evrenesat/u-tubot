package dev.utubot.phone.ui

import android.graphics.BitmapFactory
import android.net.Uri
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.AssistChip
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.produceState
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import android.Manifest
import android.content.pm.PackageManager
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.LocalContentColor
import androidx.compose.ui.draw.scale
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.platform.LocalContext
import androidx.core.content.ContextCompat
import dev.utubot.phone.voice.VoiceState
import dev.utubot.phone.voice.VoiceStatus
import dev.utubot.phone.model.Ask
import dev.utubot.phone.model.ScreenState
import dev.utubot.phone.state.PhoneUi
import dev.utubot.phone.state.isOpen
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

@Composable
fun PairScreen(
    error: String?,
    onPair: (server: String, code: String) -> Unit,
    onQr: (Uri) -> Unit,
) {
    var server by remember { mutableStateOf("") }
    var code by remember { mutableStateOf("") }
    val picker = rememberLauncherForActivityResult(ActivityResultContracts.GetContent()) { uri ->
        uri?.let(onQr)
    }
    Column(
        modifier = Modifier.fillMaxSize().padding(24.dp),
        verticalArrangement = Arrangement.Center,
    ) {
        Text("Pair with u·tubot", style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.Bold)
        Spacer(Modifier.height(8.dp))
        Text(
            "On the web admin, show the phone QR (Devices, Link a TV) and pick its picture, or enter the server address and a pairing code from the TV or web admin. Addresses use https.",
            style = MaterialTheme.typography.bodyMedium,
        )
        Spacer(Modifier.height(20.dp))
        OutlinedTextField(
            value = server,
            onValueChange = { server = it },
            label = { Text("Server address") },
            singleLine = true,
            modifier = Modifier.fillMaxWidth(),
        )
        Spacer(Modifier.height(12.dp))
        OutlinedTextField(
            value = code,
            onValueChange = { code = it.filter(Char::isDigit).take(6) },
            label = { Text("Pairing code") },
            singleLine = true,
            modifier = Modifier.fillMaxWidth(),
        )
        Spacer(Modifier.height(16.dp))
        Button(
            onClick = { onPair(server, code) },
            modifier = Modifier.fillMaxWidth().height(52.dp),
        ) { Text("Pair") }
        Spacer(Modifier.height(8.dp))
        OutlinedButton(
            onClick = { picker.launch("image/*") },
            modifier = Modifier.fillMaxWidth().height(52.dp),
        ) { Text("Pair from a QR picture") }
        if (error != null) {
            Spacer(Modifier.height(12.dp))
            Text(error, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodyMedium)
        }
    }
}

@Composable
fun HomeScreen(
    ui: PhoneUi,
    voice: VoiceStatus,
    voiceError: String?,
    wakeConfigured: Boolean,
    onMic: () -> Unit,
    onToggleListening: () -> Unit,
    onSettings: () -> Unit,
    onAsk: (String, () -> Unit) -> Unit,
) {
    var question by remember { mutableStateOf("") }
    val context = LocalContext.current
    var permissionDenied by remember { mutableStateOf(false) }
    var pending by remember { mutableStateOf<(() -> Unit)?>(null) }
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
    LazyColumn(
        modifier = Modifier.fillMaxSize().padding(horizontal = 16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
        contentPadding = PaddingValues(vertical = 16.dp),
    ) {
        item { NowOnTv(ui.screen, ui.frame, ui.frameSerial) }
        item {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Button(
                    onClick = { onAsk("") {} },
                    enabled = !ui.asking,
                    modifier = Modifier.weight(1f).height(MIC_SIZE),
                ) { Text("What am I seeing?", style = MaterialTheme.typography.titleMedium) }
                Spacer(Modifier.width(12.dp))
                MicButton(voice.state) { withMic(onMic) }
            }
        }
        item {
            VoiceCard(voice, wakeConfigured, onToggle = { if (voice.state == VoiceState.Idle) withMic(onToggleListening) else onToggleListening() })
        }
        voiceLine(permissionDenied, voiceError)?.let { text ->
            item { Text(text, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodyMedium) }
        }
        item {
            Row(verticalAlignment = Alignment.CenterVertically) {
                OutlinedTextField(
                    value = question,
                    onValueChange = { question = it },
                    label = { Text("Ask about the screen") },
                    modifier = Modifier.weight(1f),
                )
                Spacer(Modifier.width(8.dp))
                Button(
                    onClick = { onAsk(question) { question = "" } },
                    enabled = !ui.asking && question.isNotBlank(),
                ) { Text("Ask") }
            }
        }
        if (ui.error != null) {
            item { Text(ui.error, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodyMedium) }
        }
        item {
            Text("Answers", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold)
        }
        if (ui.asks.isEmpty()) {
            item { Text("No answers yet.", style = MaterialTheme.typography.bodyMedium) }
        }
        items(ui.asks, key = { it.id }) { ask -> AskCard(ask, ui.askFrames[ask.id]) }
        item {
            TextButton(onClick = onSettings) { Text("Settings") }
        }
    }
}

private val MIC_SIZE = 72.dp

private fun voiceLine(denied: Boolean, error: String?): String? = when {
    denied -> "Microphone permission is needed to ask by voice."
    else -> error
}

private fun stateText(voice: VoiceStatus, wakeConfigured: Boolean): String = when (voice.state) {
    VoiceState.Idle -> "Voice is off"
    VoiceState.Listening -> if (voice.wakeActive) "Listening for \"R2T4\"" else if (wakeConfigured) "Listening (push to talk, wake word failed)" else "Listening (push to talk)"
    VoiceState.Recording -> "Recording… ${voice.elapsedS}s. Tap the mic to send."
    VoiceState.Transcribing -> "Transcribing…"
    VoiceState.Asking -> "Asking…"
    VoiceState.Speaking -> "Reading the answer. Tap the mic to ask again."
}

@Composable
private fun VoiceCard(voice: VoiceStatus, wakeConfigured: Boolean, onToggle: () -> Unit) {
    Card(modifier = Modifier.fillMaxWidth()) {
        Row(modifier = Modifier.padding(12.dp), verticalAlignment = Alignment.CenterVertically) {
            Text(stateText(voice, wakeConfigured), style = MaterialTheme.typography.bodyMedium, modifier = Modifier.weight(1f))
            Spacer(Modifier.width(8.dp))
            OutlinedButton(onClick = onToggle) { Text(if (voice.state == VoiceState.Idle) "Start listening" else "Stop listening") }
        }
    }
}

@Composable
private fun MicButton(mic: VoiceState, onClick: () -> Unit) {
    val pulse = rememberInfiniteTransition(label = "mic")
    val scale by pulse.animateFloat(
        initialValue = 1f,
        targetValue = 1.15f,
        animationSpec = infiniteRepeatable(tween(600), RepeatMode.Reverse),
        label = "micScale",
    )
    val recording = mic == VoiceState.Recording
    val busy = mic == VoiceState.Transcribing || mic == VoiceState.Asking
    Box(modifier = Modifier.size(MIC_SIZE), contentAlignment = Alignment.Center) {
        Button(
            onClick = onClick,
            enabled = !busy,
            shape = CircleShape,
            contentPadding = PaddingValues(0.dp),
            colors = if (recording) ButtonDefaults.buttonColors(containerColor = MaterialTheme.colorScheme.error) else ButtonDefaults.buttonColors(),
            modifier = Modifier.size(MIC_SIZE).scale(if (recording) scale else 1f),
        ) {
            if (busy) {
                CircularProgressIndicator(modifier = Modifier.size(28.dp), strokeWidth = 3.dp)
            } else {
                MicGlyph(recording)
            }
        }
    }
}

@Composable
private fun MicGlyph(recording: Boolean) {
    val color = LocalContentColor.current
    Canvas(modifier = Modifier.size(32.dp)) {
        if (recording) {
            drawRoundRect(color, topLeft = Offset(size.width * 0.25f, size.height * 0.25f), size = Size(size.width * 0.5f, size.height * 0.5f), cornerRadius = CornerRadius(4f, 4f))
        } else {
            val w = size.width
            val h = size.height
            drawRoundRect(color, topLeft = Offset(w * 0.35f, h * 0.05f), size = Size(w * 0.3f, h * 0.55f), cornerRadius = CornerRadius(w * 0.15f, w * 0.15f))
            drawArc(color, 0f, 180f, false, topLeft = Offset(w * 0.2f, h * 0.25f), size = Size(w * 0.6f, h * 0.5f), style = Stroke(width = 3f))
            drawLine(color, Offset(w * 0.5f, h * 0.75f), Offset(w * 0.5f, h * 0.95f), strokeWidth = 3f)
        }
    }
}

@Composable
private fun NowOnTv(screen: ScreenState?, frame: ByteArray?, serial: Int) {
    Card(modifier = Modifier.fillMaxWidth()) {
        Column(modifier = Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text("Now on TV", style = MaterialTheme.typography.labelLarge)
            if (screen == null) {
                Text("Waiting for the TV…", style = MaterialTheme.typography.bodyMedium)
                return@Column
            }
            Frame(frame, serial, Modifier.fillMaxWidth().height(180.dp))
            Text(screen.title ?: "Nothing playing", style = MaterialTheme.typography.titleMedium, maxLines = 2, overflow = TextOverflow.Ellipsis)
            val details = listOfNotNull(
                screen.kind,
                position(screen.positionS, screen.durationS),
                if (screen.playing) "playing" else "paused",
            ).joinToString(" · ")
            Text(details, style = MaterialTheme.typography.bodySmall)
        }
    }
}

private fun position(positionS: Double?, durationS: Double?): String? {
    if (positionS == null) return null
    val pos = clock(positionS)
    return if (durationS == null) pos else "$pos / ${clock(durationS)}"
}

private fun clock(seconds: Double): String {
    val total = seconds.toLong().coerceAtLeast(0)
    val h = total / 3600
    val m = (total % 3600) / 60
    val s = total % 60
    return if (h > 0) "%d:%02d:%02d".format(h, m, s) else "%d:%02d".format(m, s)
}

@Composable
private fun Frame(bytes: ByteArray?, serial: Int, modifier: Modifier) {
    val bitmap by produceState<ImageBitmap?>(null, bytes, serial) {
        value = bytes?.let { withContext(Dispatchers.Default) { decodeBitmap(it) } }
    }
    Box(modifier = modifier.background(MaterialTheme.colorScheme.surfaceVariant, RoundedCornerShape(8.dp)), contentAlignment = Alignment.Center) {
        val shown = bitmap
        if (shown != null) {
            Image(shown, contentDescription = "Frame of the TV", contentScale = ContentScale.Fit, modifier = Modifier.fillMaxSize())
        } else {
            Text("No frame yet", style = MaterialTheme.typography.bodySmall)
        }
    }
}

@Composable
private fun AskCard(ask: Ask, frame: ByteArray?) {
    val thumbnail by produceState<ImageBitmap?>(null, frame) {
        value = frame?.let { withContext(Dispatchers.Default) { decodeBitmap(it) } }
    }
    Card(modifier = Modifier.fillMaxWidth()) {
        Column(modifier = Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                AssistChip(onClick = {}, label = { Text(ask.status) })
                Spacer(Modifier.width(8.dp))
                Text(
                    ask.question.ifBlank { "What am I seeing?" },
                    style = MaterialTheme.typography.bodyMedium,
                    fontWeight = FontWeight.SemiBold,
                    maxLines = 2,
                    overflow = TextOverflow.Ellipsis,
                )
                if (isOpen(ask)) {
                    Spacer(Modifier.width(8.dp))
                    CircularProgressIndicator(modifier = Modifier.size(16.dp), strokeWidth = 2.dp)
                }
            }
            thumbnail?.let { Thumbnail(it) }
            when (ask.status) {
                "done" -> Markdown(ask.answer.orEmpty())
                "failed" -> Text(ask.error ?: "The question failed.", color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodyMedium)
                else -> Text("Working on it…", style = MaterialTheme.typography.bodySmall)
            }
        }
    }
}

@Composable
private fun Thumbnail(bitmap: ImageBitmap) {
    Image(
        bitmap,
        contentDescription = "Frame of the TV when asked",
        contentScale = ContentScale.Fit,
        modifier = Modifier.fillMaxWidth().height(120.dp).background(MaterialTheme.colorScheme.surfaceVariant, RoundedCornerShape(6.dp)),
    )
}

private fun decodeBitmap(bytes: ByteArray): ImageBitmap? =
    BitmapFactory.decodeByteArray(bytes, 0, bytes.size)?.asImageBitmap()
