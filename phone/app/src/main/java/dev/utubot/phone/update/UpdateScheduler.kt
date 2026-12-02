package dev.utubot.phone.update

import android.content.Context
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

    fun scheduleFirstCheck(context: Context) {
        val request = OneTimeWorkRequestBuilder<UpdateWorker>()
            .setInitialDelay(FIRST_CHECK_DELAY_S, TimeUnit.SECONDS)
            .setConstraints(constraints(wifiOnly = false))
            .setInputData(modeData(MODE_CHECK))
            .build()
        WorkManager.getInstance(context).enqueueUniqueWork(FIRST, ExistingWorkPolicy.REPLACE, request)
    }

    fun checkNow(context: Context, installNow: Boolean = false) {
        val request = OneTimeWorkRequestBuilder<UpdateWorker>()
            .setConstraints(constraints(wifiOnly = false))
            .setInputData(modeData(if (installNow) MODE_INSTALL_NOW else MODE_CHECK))
            .build()
        WorkManager.getInstance(context).enqueueUniqueWork(NOW, ExistingWorkPolicy.REPLACE, request)
    }

    fun retryInstall(context: Context) {
        val request = OneTimeWorkRequestBuilder<UpdateWorker>()
            .setInitialDelay(INSTALL_RETRY_MS, TimeUnit.MILLISECONDS)
            .setBackoffCriteria(BackoffPolicy.LINEAR, INSTALL_RETRY_MS, TimeUnit.MILLISECONDS)
            .setConstraints(constraints(wifiOnly = false))
            .setInputData(modeData(MODE_CHECK))
            .build()
        WorkManager.getInstance(context).enqueueUniqueWork(LATER, ExistingWorkPolicy.REPLACE, request)
    }

    fun constraints(wifiOnly: Boolean): Constraints =
        Constraints.Builder().setRequiredNetworkType(networkFor(wifiOnly)).build()

    private fun modeData(mode: String) = androidx.work.workDataOf(MODE_KEY to mode)
}
