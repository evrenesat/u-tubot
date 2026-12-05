package dev.utubot.phone.update

import android.content.Context
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import androidx.work.BackoffPolicy
import androidx.work.Constraints
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.ExistingWorkPolicy
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import java.util.concurrent.TimeUnit

const val MODE_KEY = "mode"
const val MODE_CHECK = "check"
const val MODE_INSTALL_NOW = "install_now"

private const val PERIODIC = "utubot-update-periodic"
private const val FIRST = "utubot-update-first"
private const val NOW = "utubot-update-now"
private const val LATER = "utubot-update-later"

/** Schedules the phone's update checks in WorkManager; the constraint follows the "Only on Wi-Fi" setting. */
object UpdateScheduler {
    fun schedulePeriodic(context: Context, wifiOnly: Boolean) {
        val request = PeriodicWorkRequestBuilder<UpdateWorker>(CHECK_INTERVAL_HOURS, TimeUnit.HOURS)
            .setConstraints(constraints(wifiOnly))
            .build()
        WorkManager.getInstance(context).enqueueUniquePeriodicWork(PERIODIC, ExistingPeriodicWorkPolicy.UPDATE, request)
    }

    fun scheduleFirstCheck(context: Context, wifiOnly: Boolean) {
        val request = OneTimeWorkRequestBuilder<UpdateWorker>()
            .setInitialDelay(FIRST_CHECK_DELAY_S, TimeUnit.SECONDS)
            .setConstraints(constraints(wifiOnly))
            .setInputData(modeData(MODE_CHECK))
            .build()
        WorkManager.getInstance(context).enqueueUniqueWork(FIRST, ExistingWorkPolicy.REPLACE, request)
    }

    /** Runs a check now; with [wifiOnly] the download waits for an unmetered network, as every other path does. */
    fun checkNow(context: Context, installNow: Boolean = false, wifiOnly: Boolean) {
        val request = OneTimeWorkRequestBuilder<UpdateWorker>()
            .setConstraints(constraints(wifiOnly))
            .setInputData(modeData(if (installNow) MODE_INSTALL_NOW else MODE_CHECK))
            .build()
        WorkManager.getInstance(context).enqueueUniqueWork(NOW, ExistingWorkPolicy.REPLACE, request)
    }

    fun retryInstall(context: Context, wifiOnly: Boolean) {
        val request = OneTimeWorkRequestBuilder<UpdateWorker>()
            .setInitialDelay(INSTALL_RETRY_MS, TimeUnit.MILLISECONDS)
            .setBackoffCriteria(BackoffPolicy.LINEAR, INSTALL_RETRY_MS, TimeUnit.MILLISECONDS)
            .setConstraints(constraints(wifiOnly))
            .setInputData(modeData(MODE_CHECK))
            .build()
        WorkManager.getInstance(context).enqueueUniqueWork(LATER, ExistingWorkPolicy.REPLACE, request)
    }

    fun constraints(wifiOnly: Boolean): Constraints =
        Constraints.Builder().setRequiredNetworkType(networkFor(wifiOnly)).build()

    /** True when the active network is unmetered (Wi-Fi or an unlimited link): a Wi-Fi-only download can start now. */
    fun onUnmetered(context: Context): Boolean {
        val manager = context.getSystemService(ConnectivityManager::class.java) ?: return false
        val caps = manager.getNetworkCapabilities(manager.activeNetwork) ?: return false
        return caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_NOT_METERED)
    }

    private fun modeData(mode: String) = androidx.work.workDataOf(MODE_KEY to mode)
}
