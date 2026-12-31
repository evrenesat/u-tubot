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
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import dev.utubot.phone.stand.StandSpot
import dev.utubot.phone.stand.standErrorSpot
import dev.utubot.phone.ui.MicButton
import dev.utubot.phone.voice.MicStatus
import dev.utubot.phone.voice.VoiceState
import dev.utubot.phone.voice.WakeAction
import dev.utubot.phone.voice.WakeMode
import dev.utubot.phone.voice.wakeActionLabel
import dev.utubot.phone.voice.wakeMenuActions
import dev.utubot.phone.voice.wakePillText
import java.time.ZoneId

private const val CHROME_CHIP_SIZE_DP = 36
private const val STAND_BUTTON_GAP_DP = 8
private const val STAND_BUTTON_PADDING_H_DP = 12
private const val STAND_BUTTON_PADDING_V_DP = 8
private const val STAND_BUTTON_TEXT = "Stand"
private const val STAND_RECONNECT_TEXT = "Reconnecting"
private const val STAND_RECONNECT_PADDING_DP = 24
private val STAND_RECONNECT_COLOR = Color.Gray

/** The microphone chip and the gear over the page; the chip turns into the error line while there is one. */
@Composable
fun BoxScope.ShellChrome(
    mic: MicStatus,
    wakeMode: WakeMode,
    zone: ZoneId,
    errorText: String?,
    onSettings: () -> Unit,
    onDismissError: () -> Unit,
    onWakeAction: (WakeAction) -> Unit,
    onStand: () -> Unit,
    menuStartOpen: Boolean = false,
) {
    var menuOpen by remember { mutableStateOf(menuStartOpen) }
    Row(
        modifier = Modifier.align(Alignment.TopEnd).padding(8.dp),
        horizontalArrangement = Arrangement.spacedBy(STAND_BUTTON_GAP_DP.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Surface(
            shape = RoundedCornerShape(percent = 50),
            color = MaterialTheme.colorScheme.surface.copy(alpha = 0.85f),
            modifier = Modifier.clip(RoundedCornerShape(percent = 50)).clickable(onClick = onStand),
        ) {
            Text(
                STAND_BUTTON_TEXT,
                modifier = Modifier.padding(horizontal = STAND_BUTTON_PADDING_H_DP.dp, vertical = STAND_BUTTON_PADDING_V_DP.dp),
                style = MaterialTheme.typography.labelMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
        Surface(
            shape = CircleShape,
            color = MaterialTheme.colorScheme.surface.copy(alpha = 0.85f),
            modifier = Modifier.size(CHROME_CHIP_SIZE_DP.dp).clip(CircleShape).clickable(onClick = onSettings),
        ) { Box(contentAlignment = Alignment.Center) { Text("⚙") } }
    }
    Surface(
        shape = RoundedCornerShape(16.dp),
        color = if (errorText != null) MaterialTheme.colorScheme.errorContainer else MaterialTheme.colorScheme.surfaceVariant.copy(alpha = 0.92f),
        modifier = Modifier.align(Alignment.TopStart).padding(start = 8.dp, top = 8.dp, end = 56.dp)
            .clip(RoundedCornerShape(16.dp)).clickable { if (errorText != null) onDismissError() else menuOpen = true },
    ) {
        Box {
            Text(
                errorText ?: wakePillText(wakeMode, mic, zone),
                modifier = Modifier.padding(horizontal = 12.dp, vertical = 6.dp),
                style = MaterialTheme.typography.labelMedium,
                color = if (errorText != null) MaterialTheme.colorScheme.onErrorContainer else MaterialTheme.colorScheme.onSurfaceVariant,
            )
            DropdownMenu(expanded = menuOpen, onDismissRequest = { menuOpen = false }) {
                wakeMenuActions(wakeMode).forEach { action ->
                    DropdownMenuItem(
                        text = { Text(wakeActionLabel(action)) },
                        onClick = {
                            menuOpen = false
                            onWakeAction(action)
                        },
                    )
                }
            }
        }
    }
}

/** The page did not load: the reason, a line while the shell retries by itself, a Retry, Settings and the microphone.
 *  In the stand it is a black screen with one dim, moving "Reconnecting" line and no buttons. */
@Composable
fun ShellError(
    message: String,
    voiceState: VoiceState,
    retrying: Boolean,
    onRetry: () -> Unit,
    onSettings: () -> Unit,
    onMic: () -> Unit,
    stand: Boolean = false,
    standFailures: Int = 0,
) {
    if (stand) {
        ShellErrorStand(standFailures)
        return
    }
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

/** The stand's failed page: black, and one dim line at the spot the retry count moves to, so it does not burn in. */
@Composable
private fun ShellErrorStand(failures: Int) {
    Surface(modifier = Modifier.fillMaxSize(), color = Color.Black) {
        Box(Modifier.fillMaxSize()) {
            Text(
                STAND_RECONNECT_TEXT,
                modifier = Modifier.align(standSpot(standErrorSpot(failures))).padding(STAND_RECONNECT_PADDING_DP.dp),
                style = MaterialTheme.typography.bodyMedium,
                color = STAND_RECONNECT_COLOR,
            )
        }
    }
}

private fun standSpot(spot: StandSpot): Alignment = when (spot) {
    StandSpot.TopStart -> Alignment.TopStart
    StandSpot.TopEnd -> Alignment.TopEnd
    StandSpot.BottomStart -> Alignment.BottomStart
    StandSpot.BottomEnd -> Alignment.BottomEnd
}
