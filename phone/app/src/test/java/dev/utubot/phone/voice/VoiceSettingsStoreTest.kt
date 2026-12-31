package dev.utubot.phone.voice

import androidx.datastore.preferences.core.PreferenceDataStoreFactory
import androidx.datastore.preferences.core.stringPreferencesKey
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

@OptIn(ExperimentalCoroutinesApi::class)
class VoiceSettingsStoreTest {
    @get:Rule val folder = TemporaryFolder()

    private fun store() = VoiceSettingsStore(
        PreferenceDataStoreFactory.create { folder.newFile("utubot_voice_${System.nanoTime()}.preferences_pb") },
    )

    @Test
    fun micSourceAndGainSurviveASaveAndARead() = runTest {
        val store = store()
        val saved = VoiceSettings(micSource = MicSource.Unprocessed, inputGain = 2.5f, sensitivity = Sensitivity.High)
        store.save(saved)
        val read = store.settings.first()
        assertEquals(MicSource.Unprocessed, read.micSource)
        assertEquals(2.5f, read.inputGain, 0f)
        assertEquals(Sensitivity.High, read.sensitivity)
    }

    @Test
    fun gainOutsideTheRangeIsClampedOnTheWayIn() = runTest {
        val store = store()
        store.save(VoiceSettings(inputGain = 9f, micSource = MicSource.Mic))
        val read = store.settings.first()
        assertEquals(MAX_INPUT_GAIN, read.inputGain, 0f)
        assertEquals(MicSource.Mic, read.micSource)
    }

    @Test
    fun aStoredSliderValueReachesTheDetector() = runTest {
        val store = store()
        val scorer = ScriptedScorer(ArrayDeque())
        val detector = OpenWakeWordDetector(scorer, WakeWordFixtures.meta, Sensitivity.Medium)
        store.save(VoiceSettings(sensitivity = Sensitivity.Low, inputGain = 3f))
        applyVoiceSettings(detector, store.settings.first())
        assertEquals(Sensitivity.Low, detector.sensitivity)
        assertEquals(3f, detector.gain, 0f)
        detector.close()
    }

    @Test
    fun theSlidersApplyWithoutADetector() {
        applySliders(null, Sensitivity.High, 2f)
    }

    @Test
    fun theSlidersReachALiveDetector() {
        val detector = OpenWakeWordDetector(ScriptedScorer(ArrayDeque()), WakeWordFixtures.meta, Sensitivity.Medium)
        applySliders(detector, Sensitivity.High, 1.5f)
        assertEquals(Sensitivity.High, detector.sensitivity)
        assertEquals(1.5f, detector.gain, 0f)
        detector.close()
    }

    @Test
    fun aMicSourceResetIsStoredWithoutTouchingTheSliders() = runTest {
        val store = store()
        store.save(VoiceSettings(micSource = MicSource.Unprocessed, inputGain = 2.5f))
        store.saveMicSource(MicSource.VoiceRecognition)
        val read = store.settings.first()
        assertEquals(MicSource.VoiceRecognition, read.micSource)
        assertEquals(2.5f, read.inputGain, 0f)
    }

    @Test
    fun theListenScopeIsAlwaysByDefault() = runTest {
        assertEquals(ListenScope.Always, VoiceSettings().listenScope)
        assertEquals(ListenScope.Always, store().settings.first().listenScope)
    }

    @Test
    fun theListenScopeSurvivesASaveAndARead() = runTest {
        val store = store()
        store.save(VoiceSettings(listenScope = ListenScope.ForegroundOnly))
        assertEquals(ListenScope.ForegroundOnly, store.settings.first().listenScope)
        store.save(VoiceSettings())
        assertEquals(ListenScope.Always, store.settings.first().listenScope)
    }

    @Test
    fun theListenScopeIsStoredUnderItsOwnKey() = runTest {
        val data = PreferenceDataStoreFactory.create { folder.newFile("utubot_scope_${System.nanoTime()}.preferences_pb") }
        VoiceSettingsStore(data).save(VoiceSettings(listenScope = ListenScope.ForegroundOnly))
        assertEquals("foreground", data.data.first()[stringPreferencesKey("listen_scope")])
    }

    @Test
    fun aStoredScopeItDoesNotKnowReadsAsAlways() {
        assertEquals(ListenScope.ForegroundOnly, ListenScope.fromParam("foreground"))
        assertEquals(ListenScope.Always, ListenScope.fromParam("always"))
        assertEquals(ListenScope.Always, ListenScope.fromParam("a-later-scope"))
        assertEquals(ListenScope.Always, ListenScope.fromParam(null))
    }

    @Test
    fun sleepSettingsSurviveASaveAndARead() = runTest {
        val store = store()
        store.save(VoiceSettings(sleepAfterMin = 60, sleepAwakeWhileCharging = true))
        val read = store.settings.first()
        assertEquals(60, read.sleepAfterMin)
        assertTrue(read.sleepAwakeWhileCharging)
    }

    @Test
    fun aMissingSleepSettingReadsTheDefaults() {
        val empty = VoiceSettingsStore(
            PreferenceDataStoreFactory.create { folder.newFile("utubot_sleep_${System.nanoTime()}.preferences_pb") },
        )
        assertEquals(DEFAULT_SLEEP_AFTER_MIN, VoiceSettings().sleepAfterMin)
        assertFalse(VoiceSettings().sleepAwakeWhileCharging)
        kotlinx.coroutines.runBlocking {
            val read = empty.settings.first()
            assertEquals(DEFAULT_SLEEP_AFTER_MIN, read.sleepAfterMin)
            assertFalse(read.sleepAwakeWhileCharging)
        }
    }

    @Test
    fun anOddStoredSleepValueReadsAsTheDefault() = runTest {
        val store = store()
        store.save(VoiceSettings(sleepAfterMin = 7))
        assertEquals(DEFAULT_SLEEP_AFTER_MIN, store.settings.first().sleepAfterMin)
    }

    @Test
    fun aFullSaveWithAStaleSnapshotPreservesTheStoredPause() = runTest {
        val store = store()
        store.savePausedUntil(123_456L)
        store.save(VoiceSettings(sensitivity = Sensitivity.High))
        val read = store.settings.first()
        assertEquals(123_456L, read.wakePausedUntilMs)
        assertEquals(Sensitivity.High, read.sensitivity)
    }

    @Test
    fun savePausedUntilTouchesOnlyThatKey() = runTest {
        val store = store()
        store.save(VoiceSettings(sensitivity = Sensitivity.High))
        store.savePausedUntil(123L)
        val read = store.settings.first()
        assertEquals(Sensitivity.High, read.sensitivity)
        assertEquals(123L, read.wakePausedUntilMs)
        store.savePausedUntil(0L)
        assertEquals(0L, store.settings.first().wakePausedUntilMs)
    }
}

@OptIn(ExperimentalCoroutinesApi::class)
class ReleaseMicSettingTest {
    @get:Rule val folder = TemporaryFolder()

    private fun store() = VoiceSettingsStore(
        PreferenceDataStoreFactory.create { folder.newFile("utubot_release_${System.nanoTime()}.preferences_pb") },
    )

    @Test
    fun releaseMicIsOnByDefault() = runTest {
        assertTrue(VoiceSettings().releaseMicForOtherApps)
        assertTrue(store().settings.first().releaseMicForOtherApps)
    }

    @Test
    fun aSaveOfTheDefaultStoresNoChoice() = runTest {
        val store = store()
        store.save(VoiceSettings(releaseMicForOtherApps = false))
        store.save(VoiceSettings(releaseMicForOtherApps = true))
        assertTrue(store.settings.first().releaseMicForOtherApps)
    }


    @Test
    fun releaseMicSurvivesASaveAndARead() = runTest {
        val store = store()
        store.save(VoiceSettings(releaseMicForOtherApps = false))
        assertFalse(store.settings.first().releaseMicForOtherApps)
        store.save(VoiceSettings())
        assertTrue(store.settings.first().releaseMicForOtherApps)
    }
}
