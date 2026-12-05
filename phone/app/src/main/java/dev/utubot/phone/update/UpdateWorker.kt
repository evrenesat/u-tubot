package dev.utubot.phone.update

import android.content.Context
import androidx.work.CoroutineWorker
import androidx.work.WorkerParameters
import dev.utubot.phone.BuildConfig
import dev.utubot.phone.data.PairingStore
import dev.utubot.phone.net.UtubotApi
import dev.utubot.phone.voice.VoiceHub
import dev.utubot.phone.voice.VoiceSettingsStore
import kotlinx.coroutines.flow.first
import okhttp3.OkHttpClient
import java.io.File
import java.util.concurrent.TimeUnit

/** One update pass: check the feed, download the newer build, then install it or leave it for the user. */
class UpdateWorker(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {
    override suspend fun doWork(): Result {
        val now = System.currentTimeMillis()
        val pairing = PairingStore(applicationContext).pairing.first() ?: return Result.success()
        val settings = VoiceSettingsStore(applicationContext).settings.first()
        val manual = inputData.getString(MODE_KEY) == MODE_INSTALL_NOW
        val server = UtubotApi.parseBaseUrl(pairing.server) ?: return Result.success()
        if (!mayInstallNow(VoiceHub.status.value.state)) {
            if (manual) {
                UpdateHub.update { it.copy(state = UpdateState.Failed("a voice turn is running; try again when it ends")) }
            } else {
                UpdateScheduler.retryInstall(applicationContext, settings.wifiOnly)
            }
            return Result.success()
        }
        val http = OkHttpClient.Builder()
            .connectTimeout(10, TimeUnit.SECONDS)
            .readTimeout(60, TimeUnit.SECONDS)
            .build()
        UpdateHub.update { it.copy(state = UpdateState.Checking) }
        val feed = try {
            UpdateChecker(http).fetch(server)
        } catch (e: Exception) {
            UpdateHub.update { it.copy(state = UpdateState.Failed(reason(e)), lastCheckMs = now) }
            return Result.success()
        }
        UpdateHub.update { it.copy(latest = feed, lastCheckMs = now) }
        if (!isNewer(feed, BuildConfig.VERSION_CODE)) {
            UpdateHub.update { it.copy(state = UpdateState.UpToDate) }
            return Result.success()
        }
        val dir = UpdateInstallReceiver.updatesDir(applicationContext)
        val downloader = UpdateDownloader(http)
        val apk = downloader.cached(dir, feed) ?: try {
            UpdateHub.update { it.copy(state = UpdateState.Downloading(0)) }
            downloader.download(server, feed, dir) { percent ->
                UpdateHub.update { it.copy(state = UpdateState.Downloading(percent)) }
            }
        } catch (e: Exception) {
            UpdateDownloader.clear(dir)
            UpdateHub.update { it.copy(state = UpdateState.Failed(reason(e))) }
            return Result.success()
        }
        if (!applicationContext.packageManager.canRequestPackageInstalls()) {
            UpdateHub.offerPermission(applicationContext.getSharedPreferences(UPDATE_PREFS, Context.MODE_PRIVATE), feed)
        }
        if (!settings.autoUpdate && !manual) {
            UpdateNotifier.announce(applicationContext, feed)
            UpdateHub.update { it.copy(state = UpdateState.Available) }
            return Result.success()
        }
        val prefs = applicationContext.getSharedPreferences(UPDATE_PREFS, Context.MODE_PRIVATE)
        val safe = installAllowed(VoiceHub.status.value.state, manual, UpdateHub.backgroundMs(prefs, System.currentTimeMillis()))
        if (!safe) {
            UpdateHub.update { it.copy(state = UpdateState.Ready) }
            UpdateScheduler.retryInstall(applicationContext, settings.wifiOnly)
            return Result.success()
        }
        if (!applicationContext.packageManager.canRequestPackageInstalls()) {
            UpdateHub.update { it.copy(state = UpdateState.Failed(INSTALL_PERMISSION_TEXT)) }
            if (!manual) UpdateNotifier.announcePermission(applicationContext)
            return Result.success()
        }
        return try {
            UpdateHub.update { it.copy(state = UpdateState.Installing) }
            UpdateInstaller.install(applicationContext, apk)
            Result.success()
        } catch (e: Exception) {
            UpdateDownloader.clear(dir)
            UpdateHub.update { it.copy(state = UpdateState.Failed(reason(e))) }
            Result.success()
        }
    }

    private fun reason(e: Exception): String =
        (e.message ?: "unknown error").lineSequence().first().take(160)
}
