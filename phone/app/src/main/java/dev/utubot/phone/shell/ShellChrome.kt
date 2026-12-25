package dev.utubot.phone.shell

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxScope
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
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.unit.dp
import dev.utubot.phone.ui.MicButton
import dev.utubot.phone.voice.VoiceState

/** The microphone chip and the gear over the page; the chip turns into the error line while there is one. */
@Composable
fun BoxScope.ShellChrome(micLabel: String, errorText: String?, onSettings: () -> Unit, onDismissError: () -> Unit) {
    Row(
        modifier = Modifier.align(Alignment.TopEnd).padding(8.dp),
    ) {
        Surface(
            shape = CircleShape,
            color = MaterialTheme.colorScheme.surface.copy(alpha = 0.85f),
            modifier = Modifier.size(36.dp).clip(CircleShape).clickable(onClick = onSettings),
        ) { Box(contentAlignment = Alignment.Center) { Text("⚙") } }
    }
    Surface(
        shape = RoundedCornerShape(16.dp),
        color = if (errorText != null) MaterialTheme.colorScheme.errorContainer else MaterialTheme.colorScheme.surfaceVariant.copy(alpha = 0.92f),
        modifier = Modifier.align(Alignment.TopStart).padding(start = 8.dp, top = 8.dp, end = 56.dp)
            .clip(RoundedCornerShape(16.dp)).clickable { onDismissError() },
    ) {
        Text(
            errorText ?: "Microphone: $micLabel",
            modifier = Modifier.padding(horizontal = 12.dp, vertical = 6.dp),
            style = MaterialTheme.typography.labelMedium,
            color = if (errorText != null) MaterialTheme.colorScheme.onErrorContainer else MaterialTheme.colorScheme.onSurfaceVariant,
        )
    }
}

/** The page did not load: the reason, a line while the shell retries by itself, a Retry, Settings and the microphone. */
@Composable
fun ShellError(message: String, voiceState: VoiceState, retrying: Boolean, onRetry: () -> Unit, onSettings: () -> Unit, onMic: () -> Unit) {
    Surface(modifier = Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background) {
        Column(
            modifier = Modifier.padding(24.dp),
            verticalArrangement = Arrangement.Center,
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            Text("Cannot load the page", style = MaterialTheme.typography.titleLarge)
            Text(message, style = MaterialTheme.typography.bodyMedium, modifier = Modifier.padding(vertical = 12.dp))
            if (retrying) {
                Text("Trying again by itself.", style = MaterialTheme.typography.bodySmall, modifier = Modifier.padding(bottom = 12.dp))
            }
            Button(onClick = onRetry) { Text("Retry") }
            Button(onClick = onSettings, modifier = Modifier.padding(top = 8.dp)) { Text("Settings") }
            MicButton(voiceState) { onMic() }
        }
    }
}