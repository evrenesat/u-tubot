package dev.utubot.phone.update

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class UpdateStatusStoreTest {
    private val feed = UpdateFeed(12, "0.3.9", "utubot-phone-0.3.9.apk", "a".repeat(64), 10L)

    private fun roundTrip(status: UpdateStatus, previous: Map<String, String?> = emptyMap(), installed: Int = 11): UpdateStatus =
        statusFromEntries(statusEntries(status, previous), installed)

    private fun restore(vararg saved: Map<String, String?>, installed: Int = 11): UpdateStatus =
        statusFromEntries(saved.fold(emptyMap()) { acc, next -> acc + next }, installed)

    @Test
    fun aStatusSurvivesARestart() {
        val saved = UpdateStatus(latest = feed, lastCheckMs = 1_700_000_000_000L, state = UpdateState.Available)
        assertEquals(saved, roundTrip(saved))
    }

    @Test
    fun notesSurviveARestart() {
        val withNotes = feed.copy(changelog = listOf("Faster search", "New film page"))
        val saved = UpdateStatus(latest = withNotes, lastCheckMs = 1_700_000_000_000L, state = UpdateState.Available)
        assertEquals(saved, roundTrip(saved))
    }

    @Test
    fun aFailureKeepsItsReason() {
        val saved = UpdateStatus(latest = null, lastCheckMs = 42L, state = UpdateState.Failed("No connection"))
        assertEquals(saved, roundTrip(saved))
    }

    @Test
    fun aTransientStateAfterAFailureRestoresTheFeedNotTheOldFailure() {
        val before = statusEntries(UpdateStatus(latest = feed, state = UpdateState.Failed("Feed HTTP 500")), emptyMap())
        val checking = statusEntries(UpdateStatus(latest = feed, state = UpdateState.Checking), before)
        val restored = restore(before, checking)
        assertEquals(UpdateState.Available, restored.state)
        assertEquals(feed, restored.latest)
        val withoutFeed = restore(before, checking, installed = 13)
        assertEquals(UpdateState.UpToDate, withoutFeed.state)
    }

    @Test
    fun aTransientStateAfterReadyRestoresReady() {
        val before = statusEntries(UpdateStatus(latest = feed, state = UpdateState.Ready), emptyMap())
        val installing = statusEntries(UpdateStatus(latest = feed, state = UpdateState.Installing), before)
        assertEquals(UpdateState.Ready, restore(before, installing).state)
    }

    @Test
    fun aTransientStateAfterAvailableRestoresAvailable() {
        val before = statusEntries(UpdateStatus(latest = feed, state = UpdateState.Available), emptyMap())
        val downloading = statusEntries(UpdateStatus(latest = feed, state = UpdateState.Downloading(40)), before)
        assertEquals(UpdateState.Available, restore(before, downloading).state)
    }

    @Test
    fun aMissingOrBrokenEntryReadsAsTheDefault() {
        assertEquals(UpdateStatus(), statusFromEntries(emptyMap(), installed = 11))
        val broken = mapOf(KEY_STATE to "Available", KEY_CODE to "not a number", KEY_LAST_CHECK to "x")
        assertEquals(UpdateStatus(state = UpdateState.Available), statusFromEntries(broken, installed = 11))
    }

    @Test
    fun aFeedWithAMissingFieldIsDropped() {
        val partial = mapOf(KEY_STATE to "UpToDate", KEY_CODE to "12", KEY_NAME to "0.3.9")
        assertNull(statusFromEntries(partial, installed = 11).latest)
        assertEquals(UpdateState.UpToDate, statusFromEntries(partial, installed = 11).state)
    }

    @Test
    fun theWaitingLinesAreNamedInTheSettingsText() {
        assertEquals("Update 0.3.9 available (tap Install to install it)", stateText(UpdateState.Available, feed, UpdateStringsXml.ready()))
        assertEquals("Update 0.3.9 ready (tap Install)", stateText(UpdateState.Ready, feed, UpdateStringsXml.ready()))
        assertEquals("waiting for your confirmation", stateText(UpdateState.AwaitingConfirm, feed, UpdateStringsXml.ready()))
        assertEquals("No connection", stateText(UpdateState.Failed("No connection"), feed, UpdateStringsXml.ready()).removePrefix("failed: "))
    }

    @Test
    fun aRestartAfterAnInstallShowsUpToDateNotTheOldAvailable() {
        val saved = statusEntries(UpdateStatus(latest = feed, state = UpdateState.Available), emptyMap())
        assertEquals(UpdateState.UpToDate, restore(saved, installed = 12).state)
        assertEquals(UpdateState.UpToDate, restore(saved, installed = 13).state)
    }

    @Test
    fun aRestartWithANewerVersionKnownIsNeverUpToDate() {
        val upToDate = statusEntries(UpdateStatus(latest = feed, state = UpdateState.UpToDate), emptyMap())
        assertEquals(UpdateState.Available, restore(upToDate, installed = 11).state)
        val downloading = statusEntries(UpdateStatus(latest = feed, state = UpdateState.Downloading(30)), upToDate)
        assertEquals(UpdateState.Available, restore(upToDate, downloading, installed = 11).state)
        val awaiting = statusEntries(UpdateStatus(latest = feed, state = UpdateState.AwaitingConfirm), upToDate)
        assertEquals(UpdateState.Available, restore(upToDate, awaiting, installed = 11).state)
    }

    @Test
    fun aSavedReadyOrFailureKeepsItsStateWhileANewerVersionIsKnown() {
        val ready = statusEntries(UpdateStatus(latest = feed, state = UpdateState.Ready), emptyMap())
        assertEquals(UpdateState.Ready, restore(ready, installed = 11).state)
        val failed = statusEntries(UpdateStatus(latest = feed, state = UpdateState.Failed("install failed (code 7)")), emptyMap())
        assertEquals(UpdateState.Failed("install failed (code 7)"), restore(failed, installed = 11).state)
    }

    @Test
    fun aFirstRunWithoutAFeedIsStillWaitingForTheFirstCheck() {
        assertEquals(UpdateState.Idle, statusFromEntries(emptyMap(), installed = 11).state)
    }
}
