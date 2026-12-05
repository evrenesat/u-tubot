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

val MIC_SIZE = 64.dp

/** mm:ss for the recording timer. */
fun clockText(seconds: Int): String = "%02d:%02d".format(seconds / 60, seconds % 60)

fun stateText(voice: VoiceStatus, wakeConfigured: Boolean): String = when (voice.state) {
    VoiceState.Idle -> "Tap the mic to ask"
    VoiceState.Listening -> if (voice.wakeActive && voice.wakePhrase.isNotBlank()) "Say ${voice.wakePhrase} or tap the mic" else "Tap the mic to ask"
    VoiceState.Recording -> if (voice.timeoutS > 0) {
        "Listening. Tap to send. ${clockText(voice.elapsedS)} / ${clockText(voice.timeoutS)}"
    } else {
        "Listening. Tap to send. ${voice.elapsedS}s"
    }
    VoiceState.Draft -> "The recording hit its limit. Tap to send."
    VoiceState.Transcribing, VoiceState.Asking -> "Understanding..."
    VoiceState.Speaking -> "Speaking… tap to stop"
}

@Composable
fun MicButton(mic: VoiceState, onClick: () -> Unit) {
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
