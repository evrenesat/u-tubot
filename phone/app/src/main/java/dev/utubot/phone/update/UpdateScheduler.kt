package dev.utubot.phone.update

import android.content.Context
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import androidx.work.BackoffPolicy
import androidx.work.Constraints
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.workDataOf
import java.util.concurrent.TimeUnit

const val MODE_KEY = "mode"
const val MODE_CHECK = "check"
const val MODE_INSTALL_NOW = "install_now"
const val PATH_KEY = "path"
const val MOBILE_OK_KEY = "mobile_ok"

private const val PERIODIC = "utubot-update-periodic"
private const val FIRST = "utubot-update-first"
private const val NOW = "utubot-update-now"
private const val LATER = "utubot-update-later"
private const val UNMETERED = "utubot-update-unmetered"

/**
 * Schedules the phone's update passes in WorkManager. Every pass needs a network (the feed is a few hundred bytes, so it runs on
 * mobile data too); "Only on Wi-Fi" is applied by the worker to the APK download alone, see [downloadAllowed].
 */
object UpdateScheduler {
    fun schedulePeriodic(context: Context) {
        val request = PeriodicWorkRequestBuilder<UpdateWorker>(CHECK_INTERVAL_HOURS, TimeUnit.HOURS)
            .setConstraints(constraints())
            .setInputData(dataFor(MODE_CHECK, UpdatePath.Scheduled, mobileOk = false))
            .build()
        WorkManager.getInstance(context).enqueueUniquePeriodicWork(PERIODIC, ExistingPeriodicWorkPolicy.UPDATE, request)
    }

    fun scheduleFirstCheck(context: Context) {
        val request = OneTimeWorkRequestBuilder<UpdateWorker>()
            .setInitialDelay(FIRST_CHECK_DELAY_S, TimeUnit.SECONDS)
            .setConstraints(constraints())
            .setInputData(dataFor(MODE_CHECK, UpdatePath.Scheduled, mobileOk = false))
            .build()
        WorkManager.getInstance(context).enqueueUniqueWork(FIRST, ExistingWorkPolicy.REPLACE, request)
    }

    /** Runs a pass now. [mobileOk] is the user's yes to a download over mobile data for this one pass (Wi-Fi only on). */
    fun checkNow(context: Context, installNow: Boolean, path: UpdatePath, mobileOk: Boolean) {
        val request = OneTimeWorkRequestBuilder<UpdateWorker>()
            .setConstraints(constraints())
            .setInputData(dataFor(if (installNow) MODE_INSTALL_NOW else MODE_CHECK, path, mobileOk))
            .build()
        WorkManager.getInstance(context).enqueueUniqueWork(NOW, ExistingWorkPolicy.REPLACE, request)
    }

    /** The automatic download waiting for Wi-Fi: a one-time pass that runs only on an unmetered network. */
    fun scheduleOnUnmetered(context: Context) {
        val request = OneTimeWorkRequestBuilder<UpdateWorker>()
            .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.UNMETERED).build())
            .setInputData(dataFor(MODE_CHECK, UpdatePath.Scheduled, mobileOk = false))
            .build()
        WorkManager.getInstance(context).enqueueUniqueWork(UNMETERED, ExistingWorkPolicy.KEEP, request)
    }

    fun retryInstall(context: Context) {
        val request = OneTimeWorkRequestBuilder<UpdateWorker>()
            .setInitialDelay(INSTALL_RETRY_MS, TimeUnit.MILLISECONDS)
            .setBackoffCriteria(BackoffPolicy.LINEAR, INSTALL_RETRY_MS, TimeUnit.MILLISECONDS)
            .setConstraints(constraints())
            .setInputData(dataFor(MODE_CHECK, UpdatePath.Scheduled, mobileOk = false))
            .build()
        WorkManager.getInstance(context).enqueueUniqueWork(LATER, ExistingWorkPolicy.REPLACE, request)
    }

    fun constraints(): Constraints = Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build()

    /** True when the active network is unmetered (Wi-Fi or an unlimited link): a Wi-Fi-only download can start now. */
    fun onUnmetered(context: Context): Boolean {
        val manager = context.getSystemService(ConnectivityManager::class.java) ?: return false
        val caps = manager.getNetworkCapabilities(manager.activeNetwork) ?: return false
        return caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_NOT_METERED)
    }

    /** True when the phone has a network that reaches the internet; false tells the Settings row "No connection". */
    fun online(context: Context): Boolean {
        val manager = context.getSystemService(ConnectivityManager::class.java) ?: return false
        val caps = manager.getNetworkCapabilities(manager.activeNetwork) ?: return false
        return caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET)
    }

    private fun dataFor(mode: String, path: UpdatePath, mobileOk: Boolean) =
        workDataOf(MODE_KEY to mode, PATH_KEY to path.key, MOBILE_OK_KEY to mobileOk)
}
