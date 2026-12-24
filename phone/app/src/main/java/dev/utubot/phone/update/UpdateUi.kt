package dev.utubot.phone.update

import android.content.Context
import android.content.Intent
import android.net.Uri
import android.provider.Settings
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.AlertDialogDefaults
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

internal data class UpdatePromptCopy(val title: String, val text: String, val allow: String)

internal fun updatePromptCopy(which: UpdatePrompt): UpdatePromptCopy = when (which) {
    UpdatePrompt.Notifications -> UpdatePromptCopy(
        "Update notifications",
        "Allow u·tubot to show a notification when an update is ready? Without it, the banner on this screen is the only sign.",
        "Allow",
    )
    UpdatePrompt.InstallPermission -> UpdatePromptCopy(
        "Install updates",
        "Allow u·tubot to install its own updates? You still confirm every install.",
        "Allow",
    )
}

/** The one question about updates; "Not now" and "Allow" both record the answer for this version. */
@Composable
internal fun UpdatePromptDialog(which: UpdatePrompt, onAllow: () -> Unit, onNotNow: () -> Unit) {
    val copy = updatePromptCopy(which)
    AlertDialog(
        onDismissRequest = onNotNow,
        title = { UpdatePromptTitle(copy) },
        text = { UpdatePromptMessage(copy) },
        confirmButton = { UpdatePromptAllowButton(copy, onAllow) },
        dismissButton = { DialogNotNowButton(onNotNow) },
    )
}

@Composable
internal fun UpdatePromptTitle(copy: UpdatePromptCopy) {
    Text(copy.title, style = MaterialTheme.typography.headlineSmall, color = AlertDialogDefaults.titleContentColor)
}

@Composable
internal fun UpdatePromptMessage(copy: UpdatePromptCopy) {
    Text(copy.text, style = MaterialTheme.typography.bodyMedium, color = AlertDialogDefaults.textContentColor)
}

@Composable
internal fun UpdatePromptAllowButton(copy: UpdatePromptCopy, onAllow: () -> Unit) {
    TextButton(onClick = onAllow) { Text(copy.allow) }
}

@Composable
internal fun DialogNotNowButton(onNotNow: () -> Unit) {
    TextButton(onClick = onNotNow) { Text("Not now") }
}

@Composable
internal fun UpdatePromptDialogPanel(which: UpdatePrompt, onAllow: () -> Unit, onNotNow: () -> Unit) {
    val copy = updatePromptCopy(which)
    DialogPanel {
        UpdatePromptTitle(copy)
        UpdatePromptMessage(copy)
        DialogButtons {
            DialogNotNowButton(onNotNow)
            UpdatePromptAllowButton(copy, onAllow)
        }
    }
}

/** The download question a pass raises when only Wi-Fi is on and no Wi-Fi is connected. */
@Composable
internal fun MobileDataDialog(onUseMobileData: () -> Unit, onNotNow: () -> Unit) {
    AlertDialog(
        onDismissRequest = onNotNow,
        text = { MobileDataMessage() },
        confirmButton = { MobileDataAllowButton(onUseMobileData) },
        dismissButton = { DialogNotNowButton(onNotNow) },
    )
}

@Composable
internal fun MobileDataMessage() {
    Text(
        "Download over mobile data? Only on Wi-Fi is on and no Wi-Fi is connected.",
        style = MaterialTheme.typography.bodyMedium,
        color = AlertDialogDefaults.textContentColor,
    )
}

@Composable
internal fun MobileDataAllowButton(onUseMobileData: () -> Unit) {
    TextButton(onClick = onUseMobileData) { Text("Use mobile data") }
}

@Composable
internal fun MobileDataDialogPanel(onUseMobileData: () -> Unit, onNotNow: () -> Unit) {
    DialogPanel {
        MobileDataMessage()
        DialogButtons {
            DialogNotNowButton(onNotNow)
            MobileDataAllowButton(onUseMobileData)
        }
    }
}

@Composable
private fun DialogPanel(content: @Composable ColumnScope.() -> Unit) {
    Surface(
        shape = AlertDialogDefaults.shape,
        color = AlertDialogDefaults.containerColor,
    ) {
        Column(modifier = Modifier.padding(24.dp), content = content)
    }
}

@Composable
private fun DialogButtons(content: @Composable RowScope.() -> Unit) {
    Row(
        modifier = Modifier.fillMaxWidth().padding(top = 24.dp),
        horizontalArrangement = Arrangement.End,
        content = content,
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