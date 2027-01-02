package dev.utubot.phone.update

import android.content.SharedPreferences
import android.content.pm.PackageInstaller
import dev.utubot.phone.voice.VOICE_OPEN_REQUEST
import dev.utubot.phone.voice.VoiceState
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class UpdatePolicyTest {
    private val feed = UpdateFeed(12, "0.3.9", "utubot-phone-0.3.9.apk", "a".repeat(64), 10L)

    @Test
    fun busyStatesDeferTheInstall() {
        assertTrue(loopBusy(VoiceState.Recording))
        assertTrue(loopBusy(VoiceState.Transcribing))
        assertTrue(loopBusy(VoiceState.Speaking))
        assertFalse(loopBusy(VoiceState.Idle))
        assertFalse(loopBusy(VoiceState.Listening))
    }

    @Test
    fun automaticInstallWaitsForIdleLoopAndThirtySecondsInBackground() {
        assertFalse(installAllowed(VoiceState.Recording, manual = false, backgroundMs = 60_000L))
        assertFalse(installAllowed(VoiceState.Idle, manual = false, backgroundMs = 29_999L))
        assertTrue(installAllowed(VoiceState.Idle, manual = false, backgroundMs = 30_000L))
    }

    @Test
    fun manualInstallDuringARecordingIsRefused() {
        assertFalse(mayInstallNow(VoiceState.Recording))
        assertFalse(installAllowed(VoiceState.Recording, manual = true, backgroundMs = 0L))
        assertTrue(installAllowed(VoiceState.Idle, manual = true, backgroundMs = 0L))
    }

    @Test
    fun theStandHoldsTheInstallInEveryVoiceState() {
        VoiceState.entries.forEach { state ->
            assertFalse("$state", mayInstallNow(state, standOn = true))
            assertEquals("$state", !loopBusy(state), mayInstallNow(state, standOn = false))
        }
    }

    @Test
    fun backgroundTimeComesFromThePersistedLeaveTime() {
        assertEquals(0L, backgroundElapsedMs(NOT_IN_BACKGROUND, now = 1_000_000L))
        assertEquals(45_000L, backgroundElapsedMs(lastBackgroundMs = 955_000L, now = 1_000_000L))
        assertEquals(0L, backgroundElapsedMs(lastBackgroundMs = 1_000_500L, now = 1_000_000L))
    }

    @Test
    fun aCachedApkInAFreshProcessInstallsOnceThePersistedTimeIsEnough() {
        val leftAt = 1_000_000L
        assertFalse(installAllowed(VoiceState.Idle, manual = false, backgroundMs = backgroundElapsedMs(leftAt, leftAt + 10_000L)))
        assertTrue(installAllowed(VoiceState.Idle, manual = false, backgroundMs = backgroundElapsedMs(leftAt, leftAt + 30_000L)))
    }

    @Test
    fun retryIsTenMinutesLater() {
        assertEquals(10 * 60_000L, INSTALL_RETRY_MS)
    }

    @Test
    fun wifiOnlyAsksOnceBeforeMobileDataOnCheckNow() {
        assertTrue(needsMobileConfirm(wifiOnly = true, unmeteredNow = false, apkCached = false))
        assertFalse(needsMobileConfirm(wifiOnly = true, unmeteredNow = true, apkCached = false))
        assertFalse(needsMobileConfirm(wifiOnly = false, unmeteredNow = false, apkCached = false))
    }

    @Test
    fun aCachedApkInstallsWithoutAskingAboutMobileData() {
        assertFalse(needsMobileConfirm(wifiOnly = true, unmeteredNow = false, apkCached = true))
        assertEquals(TapAction.Run, tapAction(wifiOnly = true, unmeteredNow = false, apkCached = true))
        assertEquals(TapAction.Ask, tapAction(wifiOnly = true, unmeteredNow = false, apkCached = false))
    }

    @Test
    fun aDownloadThatWaitsForWifiIsQueuedNotSkipped() {
        assertTrue(downloadWaits(cached = false, path = UpdatePath.Scheduled, wifiOnly = true, mobileOk = false, unmeteredNow = false))
        assertFalse(downloadWaits(cached = false, path = UpdatePath.Scheduled, wifiOnly = true, mobileOk = false, unmeteredNow = true))
        assertFalse(downloadWaits(cached = true, path = UpdatePath.Scheduled, wifiOnly = true, mobileOk = false, unmeteredNow = false))
        assertFalse(downloadWaits(cached = false, path = UpdatePath.CheckNow, wifiOnly = true, mobileOk = true, unmeteredNow = false))
    }

    @Test
    fun scheduledPassDownloadsOnlyOnAnUnmeteredNetworkWhenWifiOnlyIsOn() {
        assertFalse(downloadAllowed(UpdatePath.Scheduled, wifiOnly = true, mobileOk = true, unmeteredNow = false))
        assertTrue(downloadAllowed(UpdatePath.Scheduled, wifiOnly = true, mobileOk = false, unmeteredNow = true))
        assertTrue(downloadAllowed(UpdatePath.Scheduled, wifiOnly = false, mobileOk = false, unmeteredNow = false))
    }

    @Test
    fun checkNowDownloadsOverMobileDataOnlyWhenTheUserSaidYes() {
        assertFalse(downloadAllowed(UpdatePath.CheckNow, wifiOnly = true, mobileOk = false, unmeteredNow = false))
        assertTrue(downloadAllowed(UpdatePath.CheckNow, wifiOnly = true, mobileOk = true, unmeteredNow = false))
    }

    @Test
    fun notificationTapDownloadsOverMobileDataOnlyWhenTheUserSaidYes() {
        assertFalse(downloadAllowed(UpdatePath.Tap, wifiOnly = true, mobileOk = false, unmeteredNow = false))
        assertTrue(downloadAllowed(UpdatePath.Tap, wifiOnly = true, mobileOk = true, unmeteredNow = false))
        assertTrue(downloadAllowed(UpdatePath.Tap, wifiOnly = true, mobileOk = false, unmeteredNow = true))
    }

    @Test
    fun everyPathNamesItselfInTheWorkData() {
        assertEquals(UpdatePath.Scheduled, UpdatePath.fromKey(UpdatePath.Scheduled.key))
        assertEquals(UpdatePath.CheckNow, UpdatePath.fromKey(UpdatePath.CheckNow.key))
        assertEquals(UpdatePath.Tap, UpdatePath.fromKey(UpdatePath.Tap.key))
        assertEquals(UpdatePath.Scheduled, UpdatePath.fromKey(null))
    }

    @Test
    fun offlineFailureSaysNoConnection() {
        assertEquals("No connection", failureText("Unable to resolve host", online = false))
        assertEquals("Feed HTTP 500", failureText("Feed HTTP 500", online = true))
    }

    @Test
    fun bannerShowsForAWaitingUpdateAndHidesDuringEveryVoiceTurn() {
        assertEquals("Update 0.3.9 available", bannerText(UpdateState.Available, feed, VoiceState.Idle, installed = 11, UpdateStringsXml.ready()))
        assertEquals("Update 0.3.9 available", bannerText(UpdateState.Available, feed, VoiceState.Listening, installed = 11, UpdateStringsXml.ready()))
        assertEquals("Update 0.3.9 ready (tap Install)", bannerText(UpdateState.Ready, feed, VoiceState.Idle, installed = 11, UpdateStringsXml.ready()))
        for (voice in listOf(VoiceState.Recording, VoiceState.Transcribing, VoiceState.Speaking)) {
            assertEquals(null, bannerText(UpdateState.Available, feed, voice, installed = 11, UpdateStringsXml.ready()))
            assertEquals(null, bannerText(UpdateState.Ready, feed, voice, installed = 11, UpdateStringsXml.ready()))
        }
    }

    @Test
    fun bannerIsHiddenWithoutANewerVersion() {
        assertEquals(null, bannerText(UpdateState.Available, null, VoiceState.Idle, installed = 11, UpdateStringsXml.ready()))
        assertEquals(null, bannerText(UpdateState.Available, feed, VoiceState.Idle, installed = 12, UpdateStringsXml.ready()))
        assertEquals(null, bannerText(UpdateState.Available, feed, VoiceState.Idle, installed = 13, UpdateStringsXml.ready()))
        assertEquals(null, bannerText(UpdateState.UpToDate, feed, VoiceState.Idle, installed = 12, UpdateStringsXml.ready()))
    }

    @Test
    fun bannerStaysWithAFailedInstallOrDownloadWhileANewerVersionIsKnown() {
        assertEquals(
            "Update 0.3.9: allow installs from this app to install updates",
            bannerText(UpdateState.Failed("allow installs from this app to install updates"), feed, VoiceState.Idle, installed = 11, UpdateStringsXml.ready()),
        )
        assertEquals("Update 0.3.9: No connection", bannerText(UpdateState.Failed("No connection"), feed, VoiceState.Idle, installed = 11, UpdateStringsXml.ready()))
        assertEquals("Downloading update 0.3.9, 40%", bannerText(UpdateState.Downloading(40), feed, VoiceState.Idle, installed = 11, UpdateStringsXml.ready()))
    }

    @Test
    fun theNotificationQuestionIsAskedOnlyOnce() {
        assertTrue(shouldAskNotifications(askedCode = 0))
        assertFalse(shouldAskNotifications(askedCode = 11))
        assertFalse(shouldAskNotifications(askedCode = 12))
    }

    @Test
    fun notificationAllowOpensTheSettingsWhereThePromptCannotAppear() {
        assertEquals(NotificationAction.OpenSettings, notificationAction(sdk = 26, requestedBefore = false))
        assertEquals(NotificationAction.OpenSettings, notificationAction(sdk = 32, requestedBefore = false))
        assertEquals(NotificationAction.Request, notificationAction(sdk = 33, requestedBefore = false))
        assertEquals(NotificationAction.OpenSettings, notificationAction(sdk = 36, requestedBefore = true))
    }

    @Test
    fun microphoneRequestRecordsTheNotificationPromptOnlyWhereItCanAppear() {
        val old = FakeSharedPreferences()
        UpdateHub.markNotificationsRequestedForMic(old, sdk = 32)
        assertFalse(UpdateHub.notificationsRequested(old))

        val current = FakeSharedPreferences()
        UpdateHub.markNotificationsRequestedForMic(current, sdk = 33)
        assertTrue(UpdateHub.notificationsRequested(current))
        assertEquals(
            NotificationAction.OpenSettings,
            notificationAction(sdk = 33, requestedBefore = UpdateHub.notificationsRequested(current)),
        )
    }

    @Test
    fun aTapRunsOnceAndNeverForARestoredOrHistoricalActivity() {
        assertTrue(tapShouldRun(hasInstallExtra = true, alreadyConsumed = false, restored = false, fromHistory = false))
        assertFalse(tapShouldRun(hasInstallExtra = true, alreadyConsumed = true, restored = false, fromHistory = false))
        assertFalse(tapShouldRun(hasInstallExtra = true, alreadyConsumed = false, restored = true, fromHistory = false))
        assertFalse(tapShouldRun(hasInstallExtra = true, alreadyConsumed = false, restored = false, fromHistory = true))
        assertFalse(tapShouldRun(hasInstallExtra = false, alreadyConsumed = false, restored = false, fromHistory = false))
    }

    @Test
    fun aNewerVersionKnownIsWhatTheBannerAndInstallButtonFollow() {
        assertTrue(newerKnown(feed, installed = 11))
        assertFalse(newerKnown(feed, installed = 12))
        assertFalse(newerKnown(null, installed = 11))
    }

    @Test
    fun aMissingInstallPermissionIsNamedInTheSettingsRow() {
        assertTrue(INSTALL_PERMISSION_TEXT.contains("allow installs from this app"))
    }

    @Test
    fun notifiesOncePerVersion() {
        assertTrue(shouldNotify(notifiedCode = 11, feed = feed))
        assertFalse(shouldNotify(notifiedCode = 12, feed = feed))
        assertFalse(shouldNotify(notifiedCode = 13, feed = feed))
    }

    @Test
    fun installAlwaysRequiresTheUserToConfirm() {
        assertEquals(PackageInstaller.SessionParams.USER_ACTION_REQUIRED, sessionUserAction())
    }

    @Test
    fun checkNowWithNoKnownNewerBuildNeverAsksAboutMobileData() {
        assertEquals(TapAction.Run, tapAction(wifiOnly = true, unmeteredNow = false, apkCached = false, newerKnown = false))
    }

    @Test
    fun aKnownNewerBuildStillAsksBeforeADownloadOverMobileData() {
        assertEquals(TapAction.Ask, tapAction(wifiOnly = true, unmeteredNow = false, apkCached = false, newerKnown = true))
    }

    @Test
    fun notificationTapNeverDownloadsOverMobileDataSilently() {
        assertEquals(TapAction.Ask, tapAction(wifiOnly = true, unmeteredNow = false, apkCached = false))
        assertEquals(TapAction.Run, tapAction(wifiOnly = true, unmeteredNow = true, apkCached = false))
        assertEquals(TapAction.Run, tapAction(wifiOnly = false, unmeteredNow = false, apkCached = false))
    }

    @Test
    fun manualInstallIsRefusedWhileRecording() {
        assertFalse(installAllowed(VoiceState.Recording, manual = true, backgroundMs = 0L))
    }

    @Test
    fun notificationPendingIntentsHaveDistinctRequestCodes() {
        val codes = listOf(UPDATE_TAP_REQUEST, CONFIRM_REQUEST, PERMISSION_REQUEST, VOICE_OPEN_REQUEST)
        assertEquals(codes.size, codes.toSet().size)
    }

    @Test
    fun confirmIsStaleForEveryResultButThePendingOne() {
        assertTrue(confirmIsStale(PackageInstaller.STATUS_SUCCESS))
        assertTrue(confirmIsStale(PackageInstaller.STATUS_FAILURE))
        assertTrue(confirmIsStale(PackageInstaller.STATUS_FAILURE_ABORTED))
        assertFalse(confirmIsStale(PackageInstaller.STATUS_PENDING_USER_ACTION))
    }

    @Test
    fun aSecondInstallIsNotStartedWhileOneIsRunningOrWaitingForTheConfirm() {
        assertFalse(mayStartInstall(UpdateState.Installing))
        assertFalse(mayStartInstall(UpdateState.AwaitingConfirm))
        assertTrue(mayStartInstall(UpdateState.Ready))
        assertTrue(mayStartInstall(UpdateState.Available))
        assertTrue(mayStartInstall(UpdateState.Idle))
        assertTrue(mayStartInstall(UpdateState.UpToDate))
        assertTrue(mayStartInstall(UpdateState.Failed("x")))
        assertTrue(mayStartInstall(UpdateState.Checking))
        assertTrue(mayStartInstall(UpdateState.Downloading(10)))
    }

    @Test
    fun aPassStartingDuringAnInstallCannotInstallAfterItRewritesTheState() {
        var stored: UpdateState = UpdateState.Installing
        val installingAtStart = stored
        stored = UpdateState.Checking
        assertFalse(mayInstallInPass(installingAtStart, stored))
        stored = UpdateState.Ready
        assertFalse(mayInstallInPass(installingAtStart, stored))

        stored = UpdateState.AwaitingConfirm
        val awaitingAtStart = stored
        stored = UpdateState.Checking
        assertFalse(mayInstallInPass(awaitingAtStart, stored))
        stored = UpdateState.Ready
        assertFalse(mayInstallInPass(awaitingAtStart, stored))

        stored = UpdateState.Ready
        assertTrue(mayInstallInPass(stored, stored))
        stored = UpdateState.Installing
        assertFalse(mayInstallInPass(UpdateState.Ready, stored))
    }

    @Test
    fun permissionDialogIsAskedOncePerVersionInAnyMode() {
        assertTrue(shouldAskPermission(askedCode = 0, feed = feed))
        assertFalse(shouldAskPermission(askedCode = 12, feed = feed))
        assertTrue(shouldAskPermission(askedCode = 11, feed = feed))
    }

}

private class FakeSharedPreferences : SharedPreferences {
    private val values = mutableMapOf<String, Any>()

    override fun getAll(): Map<String, *> = values.toMap()
    override fun getString(key: String?, defValue: String?): String? = values[key] as? String ?: defValue
    override fun getStringSet(key: String?, defValues: Set<String>?): Set<String>? = values[key] as? Set<String> ?: defValues
    override fun getInt(key: String?, defValue: Int): Int = values[key] as? Int ?: defValue
    override fun getLong(key: String?, defValue: Long): Long = values[key] as? Long ?: defValue
    override fun getFloat(key: String?, defValue: Float): Float = values[key] as? Float ?: defValue
    override fun getBoolean(key: String?, defValue: Boolean): Boolean = values[key] as? Boolean ?: defValue
    override fun contains(key: String?): Boolean = key != null && values.containsKey(key)
    override fun edit(): SharedPreferences.Editor = Editor()
    override fun registerOnSharedPreferenceChangeListener(listener: SharedPreferences.OnSharedPreferenceChangeListener?) = Unit
    override fun unregisterOnSharedPreferenceChangeListener(listener: SharedPreferences.OnSharedPreferenceChangeListener?) = Unit

    private inner class Editor : SharedPreferences.Editor {
        private val pending = mutableMapOf<String, Any>()
        private val removed = mutableSetOf<String>()
        private var clearAll = false

        override fun putString(key: String?, value: String?): SharedPreferences.Editor {
            if (key != null) pending[key] = value ?: ""
            return this
        }

        override fun putStringSet(key: String?, values: Set<String>?): SharedPreferences.Editor {
            if (key != null) pending[key] = values ?: emptySet<String>()
            return this
        }

        override fun putInt(key: String?, value: Int): SharedPreferences.Editor {
            if (key != null) pending[key] = value
            return this
        }

        override fun putLong(key: String?, value: Long): SharedPreferences.Editor {
            if (key != null) pending[key] = value
            return this
        }

        override fun putFloat(key: String?, value: Float): SharedPreferences.Editor {
            if (key != null) pending[key] = value
            return this
        }

        override fun putBoolean(key: String?, value: Boolean): SharedPreferences.Editor {
            if (key != null) pending[key] = value
            return this
        }

        override fun remove(key: String?): SharedPreferences.Editor {
            if (key != null) removed.add(key)
            return this
        }

        override fun clear(): SharedPreferences.Editor {
            clearAll = true
            return this
        }

        override fun apply() {
            commit()
        }

        override fun commit(): Boolean {
            if (clearAll) values.clear()
            removed.forEach { values.remove(it) }
            values.putAll(pending)
            return true
        }
    }
}
