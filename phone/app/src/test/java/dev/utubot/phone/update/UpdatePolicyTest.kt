package dev.utubot.phone.update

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
        assertTrue(loopBusy(VoiceState.Draft))
        assertTrue(loopBusy(VoiceState.Transcribing))
        assertTrue(loopBusy(VoiceState.Asking))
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
    fun draftAndManualInstallDuringARecordingAreRefused() {
        assertFalse(mayInstallNow(VoiceState.Draft))
        assertFalse(mayInstallNow(VoiceState.Recording))
        assertFalse(installAllowed(VoiceState.Recording, manual = true, backgroundMs = 0L))
        assertFalse(installAllowed(VoiceState.Draft, manual = true, backgroundMs = 0L))
        assertTrue(installAllowed(VoiceState.Idle, manual = true, backgroundMs = 0L))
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
        assertTrue(needsMobileConfirm(wifiOnly = true, unmeteredNow = false))
        assertFalse(needsMobileConfirm(wifiOnly = true, unmeteredNow = true))
        assertFalse(needsMobileConfirm(wifiOnly = false, unmeteredNow = false))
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
        assertEquals("Update 0.3.9 available", bannerText(UpdateState.Available, feed, VoiceState.Idle))
        assertEquals("Update 0.3.9 available", bannerText(UpdateState.Available, feed, VoiceState.Listening))
        assertEquals("Update 0.3.9 ready", bannerText(UpdateState.Ready, feed, VoiceState.Idle))
        for (voice in listOf(VoiceState.Recording, VoiceState.Draft, VoiceState.Transcribing, VoiceState.Asking, VoiceState.Speaking)) {
            assertEquals(null, bannerText(UpdateState.Available, feed, voice))
            assertEquals(null, bannerText(UpdateState.Ready, feed, voice))
        }
    }

    @Test
    fun bannerIsHiddenWithoutAWaitingUpdate() {
        assertEquals(null, bannerText(UpdateState.UpToDate, feed, VoiceState.Idle))
        assertEquals(null, bannerText(UpdateState.Available, null, VoiceState.Idle))
        assertEquals(null, bannerText(UpdateState.Failed("x"), feed, VoiceState.Idle))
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
    fun notificationTapNeverDownloadsOverMobileDataSilently() {
        assertEquals(TapAction.Ask, tapAction(wifiOnly = true, unmeteredNow = false))
        assertEquals(TapAction.Run, tapAction(wifiOnly = true, unmeteredNow = true))
        assertEquals(TapAction.Run, tapAction(wifiOnly = false, unmeteredNow = false))
    }

    @Test
    fun manualInstallIsRefusedWhileDrafting() {
        assertFalse(installAllowed(VoiceState.Draft, manual = true, backgroundMs = 0L))
    }

    @Test
    fun notificationPendingIntentsHaveDistinctRequestCodes() {
        val codes = listOf(UPDATE_TAP_REQUEST, CONFIRM_REQUEST, PERMISSION_REQUEST, VOICE_OPEN_REQUEST)
        assertEquals(codes.size, codes.toSet().size)
    }

    @Test
    fun permissionDialogIsAskedOncePerVersionInAnyMode() {
        assertTrue(shouldAskPermission(askedCode = 0, feed = feed))
        assertFalse(shouldAskPermission(askedCode = 12, feed = feed))
        assertTrue(shouldAskPermission(askedCode = 11, feed = feed))
    }

    @Test
    fun notificationQuestionIsAskedOncePerVersion() {
        assertTrue(shouldAskNotifications(askedCode = 0, feed = feed))
        assertFalse(shouldAskNotifications(askedCode = 12, feed = feed))
        assertTrue(shouldAskNotifications(askedCode = 11, feed = feed))
    }
}
