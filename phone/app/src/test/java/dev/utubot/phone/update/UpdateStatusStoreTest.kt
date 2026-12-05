package dev.utubot.phone.update

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class UpdateStatusStoreTest {
    private val feed = UpdateFeed(12, "0.3.9", "utubot-phone-0.3.9.apk", "a".repeat(64), 10L)

    private fun roundTrip(status: UpdateStatus, previous: Map<String, String?> = emptyMap()): UpdateStatus =
        statusFromEntries(statusEntries(status, previous))

    @Test
    fun aStatusSurvivesARestart() {
        val saved = UpdateStatus(latest = feed, lastCheckMs = 1_700_000_000_000L, state = UpdateState.Available)
        assertEquals(saved, roundTrip(saved))
    }

    @Test
    fun aFailureKeepsItsReason() {
        val saved = UpdateStatus(latest = null, lastCheckMs = 42L, state = UpdateState.Failed("No connection"))
        assertEquals(saved, roundTrip(saved))
    }

    @Test
    fun aTransientStateKeepsThePreviousSavedStateAndReason() {
        val before = statusEntries(UpdateStatus(latest = feed, state = UpdateState.Failed("Feed HTTP 500")), emptyMap())
        val checking = statusEntries(UpdateStatus(latest = feed, state = UpdateState.Checking), before)
        val restored = statusFromEntries(before + checking)
        assertEquals(UpdateState.Failed("Feed HTTP 500"), restored.state)
        assertEquals(feed, restored.latest)
    }

    @Test
    fun aTransientStateAfterAvailableRestoresAvailable() {
        val before = statusEntries(UpdateStatus(latest = feed, state = UpdateState.Available), emptyMap())
        val downloading = statusEntries(UpdateStatus(latest = feed, state = UpdateState.Downloading(40)), before)
        assertEquals(UpdateState.Available, statusFromEntries(before + downloading).state)
    }

    @Test
    fun aMissingOrBrokenEntryReadsAsTheDefault() {
        assertEquals(UpdateStatus(), statusFromEntries(emptyMap()))
        val broken = mapOf(KEY_STATE to "Available", KEY_CODE to "not a number", KEY_LAST_CHECK to "x")
        assertEquals(UpdateStatus(state = UpdateState.Available), statusFromEntries(broken))
    }

    @Test
    fun aFeedWithAMissingFieldIsDropped() {
        val partial = mapOf(KEY_STATE to "UpToDate", KEY_CODE to "12", KEY_NAME to "0.3.9")
        assertNull(statusFromEntries(partial).latest)
        assertEquals(UpdateState.UpToDate, statusFromEntries(partial).state)
    }

    @Test
    fun theWaitingLinesAreNamedInTheSettingsText() {
        assertEquals("Update 0.3.9 available (tap Install to install it)", stateText(UpdateState.Available, feed))
        assertEquals("waiting for your confirmation", stateText(UpdateState.AwaitingConfirm, feed))
        assertEquals("No connection", stateText(UpdateState.Failed("No connection"), feed).removePrefix("failed: "))
    }
}
