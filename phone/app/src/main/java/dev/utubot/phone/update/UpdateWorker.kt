package dev.utubot.phone.update

import android.content.Context
import android.os.Build
import androidx.work.CoroutineWorker
import androidx.work.WorkerParameters
import dev.utubot.phone.BuildConfig
import dev.utubot.phone.data.AppSettingsStore
import dev.utubot.phone.data.PairingStore
import dev.utubot.phone.net.UtubotApi
import dev.utubot.phone.voice.VoiceHub
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import okhttp3.HttpUrl
import okhttp3.OkHttpClient
import java.util.concurrent.TimeUnit

/** One update pass: check the feed, download the newer build, then install it or leave it for the user. */
class UpdateWorker(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {
    companion object {
        private val passLock = Mutex()
    }

    override suspend fun doWork(): Result = passLock.withLock { runPass() }

    private suspend fun runPass(): Result {
        val now = System.currentTimeMillis()
        UpdateHub.attach(applicationContext)
        val stateAtStart = UpdateHub.status.value.state
        if (!mayInstallInPass(stateAtStart, UpdateHub.status.value.state)) return Result.success()
        val pairing = PairingStore(applicationContext).pairing.first() ?: return Result.success()
        val settings = AppSettingsStore(applicationContext).settings.first()
        val manual = inputData.getString(MODE_KEY) == MODE_INSTALL_NOW
        val path = UpdatePath.fromKey(inputData.getString(PATH_KEY))
        val mobileOk = inputData.getBoolean(MOBILE_OK_KEY, false)
        val server = UtubotApi.parseBaseUrl(pairing.server) ?: return Result.success()
        if (!mayInstallNow(VoiceHub.status.value.state)) {
            if (manual) {
                UpdateHub.update { it.copy(state = UpdateState.Failed("a voice turn is running; try again when it ends")) }
            } else {
                UpdateScheduler.retryInstall(applicationContext)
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
            fail(e, now)
            return Result.success()
        }
        UpdateHub.update { it.copy(latest = feed, lastCheckMs = now) }
        reportInstalled(server, pairing.token, applicationContext)
        if (!isNewer(feed, BuildConfig.VERSION_CODE)) {
            UpdateHub.update { it.copy(state = UpdateState.UpToDate) }
            return Result.success()
        }
        val prefs = applicationContext.getSharedPreferences(UPDATE_PREFS, Context.MODE_PRIVATE)
        UpdateHub.offerQuestions(applicationContext, prefs, feed)
        val unmetered = UpdateScheduler.onUnmetered(applicationContext)
        val dir = UpdateInstallReceiver.updatesDir(applicationContext)
        val downloader = UpdateDownloader(http)
        val cached = downloader.cached(dir, feed)
        if (downloadWaits(cached != null, path, settings.wifiOnly, mobileOk, unmetered)) {
            UpdateHub.update { it.copy(state = UpdateState.Available) }
            if (settings.autoUpdate && !manual) UpdateScheduler.scheduleOnUnmetered(applicationContext)
            if (!settings.autoUpdate && !manual) UpdateNotifier.announce(applicationContext, feed)
            return Result.success()
        }
        val apk = cached ?: try {
            UpdateHub.update { it.copy(state = UpdateState.Downloading(0)) }
            downloader.download(server, feed, dir) { percent ->
                UpdateHub.update { it.copy(state = UpdateState.Downloading(percent)) }
            }
        } catch (e: Exception) {
            UpdateDownloader.clear(dir)
            fail(e, now)
            return Result.success()
        }
        if (!settings.autoUpdate && !manual) {
            UpdateNotifier.announce(applicationContext, feed)
            UpdateHub.update { it.copy(state = UpdateState.Available) }
            return Result.success()
        }
        val safe = installAllowed(VoiceHub.status.value.state, manual, UpdateHub.backgroundMs(prefs, System.currentTimeMillis()))
        if (!safe) {
            UpdateHub.update { it.copy(state = UpdateState.Ready) }
            UpdateScheduler.retryInstall(applicationContext)
            return Result.success()
        }
        if (!applicationContext.packageManager.canRequestPackageInstalls()) {
            UpdateHub.setPendingInstall(prefs, true)
            UpdateHub.update { it.copy(state = UpdateState.Failed(INSTALL_PERMISSION_TEXT)) }
            if (!manual) UpdateNotifier.announcePermission(applicationContext)
            return Result.success()
        }
        if (!mayInstallInPass(stateAtStart, UpdateHub.status.value.state)) return Result.success()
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

    private fun fail(e: Exception, now: Long) {
        val online = UpdateScheduler.online(applicationContext)
        UpdateHub.update { it.copy(state = UpdateState.Failed(failureText(reason(e), online)), lastCheckMs = now) }
    }

    /**
     * Tells the server which build this phone runs, once per build: the devices page shows it next to the newest phone
     * build, so a phone that is behind is plain to see. A server that does not answer is not a failed check.
     */
    private suspend fun reportInstalled(server: HttpUrl, token: String, context: Context) {
        VersionReporter(PrefsVersionReportStore(context), UtubotApi(server, token)).report(
            BuildConfig.VERSION_NAME,
            BuildConfig.VERSION_CODE,
            Build.MODEL,
            Build.VERSION.SDK_INT,
        )
    }

    private fun reason(e: Exception): String =
        (e.message ?: "unknown error").lineSequence().first().take(160)
}
