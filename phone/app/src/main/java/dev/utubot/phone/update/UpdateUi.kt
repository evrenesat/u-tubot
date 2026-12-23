package dev.utubot.phone.update

import android.content.Context
import android.content.Intent
import android.net.Uri
import android.provider.Settings
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp

/** The main-screen strip for a waiting update; hidden during a voice turn (see [bannerText]). */
@Composable
internal fun UpdateBanner(text: String, onInstall: () -> Unit, modifier: Modifier) {
    Surface(
        shape = RoundedCornerShape(16.dp),
        color = MaterialTheme.colorScheme.secondaryContainer,
        modifier = modifier.fillMaxWidth(),
    ) {
        Row(
            verticalAlignment = Alignment.CenterVertically,
            modifier = Modifier.padding(start = 12.dp, top = 4.dp, end = 4.dp, bottom = 4.dp),
        ) {
            Text(text, modifier = Modifier.weight(1f), style = MaterialTheme.typography.labelLarge)
            TextButton(onClick = onInstall) { Text("Install") }
        }
    }
}

/** The one question about updates; "Not now" and "Allow" both record the answer for this version. */
@Composable
internal fun UpdatePromptDialog(which: UpdatePrompt, onAllow: () -> Unit, onNotNow: () -> Unit) {
    val (title, text, allow) = when (which) {
        UpdatePrompt.Notifications -> Triple(
            "Update notifications",
            "Allow u·tubot to show a notification when an update is ready? Without it, the banner on this screen is the only sign.",
            "Allow",
        )
        UpdatePrompt.InstallPermission -> Triple(
            "Install updates",
            "Allow u·tubot to install its own updates? You still confirm every install.",
            "Allow",
        )
    }
    AlertDialog(
        onDismissRequest = onNotNow,
        title = { Text(title) },
        text = { Text(text) },
        confirmButton = { TextButton(onClick = onAllow) { Text(allow) } },
        dismissButton = { TextButton(onClick = onNotNow) { Text("Not now") } },
    )
}

/** The download question a pass raises when only Wi-Fi is on and no Wi-Fi is connected. */
@Composable
internal fun MobileDataDialog(onUseMobileData: () -> Unit, onNotNow: () -> Unit) {
    AlertDialog(
        onDismissRequest = onNotNow,
        text = { Text("Download over mobile data? Only on Wi-Fi is on and no Wi-Fi is connected.") },
        confirmButton = { TextButton(onClick = onUseMobileData) { Text("Use mobile data") } },
        dismissButton = { TextButton(onClick = onNotNow) { Text("Not now") } },
    )
}

internal fun Context.openInstallSettings() {
    startActivity(
        Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:$packageName"))
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
    )
}

internal fun Context.openNotificationSettings() {
    startActivity(
        Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS)
            .putExtra(Settings.EXTRA_APP_PACKAGE, packageName)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
    )
}