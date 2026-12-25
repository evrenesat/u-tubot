package dev.utubot.phone.stand

import dev.utubot.phone.voice.FakeVoiceControl
import dev.utubot.phone.voice.ListenScope
import dev.utubot.phone.voice.ListeningController
import dev.utubot.phone.voice.VoiceHub
import dev.utubot.phone.voice.VoiceSettings
import dev.utubot.phone.voice.effectiveScope
import dev.utubot.phone.voice.effectiveWakeOn
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.runTest
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

/**
 * The stand's listening flow as the phone wires it: one StandController beside one ListeningController over a fake service that
 * models the service's own gate, so the stand's wake word has to reach the microphone and not only the app's decision.
 */
@OptIn(ExperimentalCoroutinesApi::class)
class StandFlowTest {
    @Before
    fun noStand() {
        VoiceHub.standOn = false
    }

    @After
    fun cleanStand() {
        VoiceHub.standOn = false
    }

    private class Flow(val setting: VoiceSettings) {
        val voice = FakeVoiceControl()
        private val listening = ListeningController(voice)
        lateinit var controller: StandController
            private set

        fun start(scope: CoroutineScope) {
            voice.wakeSetting = setting.wakeWordEnabled
            controller = StandController(scope)
        }

        /** What the phone does when the stand state changes: the stand's signal to the service, then the effective wake word
         *  (re)starts listening while the app is on screen, or stops it. */
        fun standChanged(appVisible: Boolean = true) {
            val on = controller.state.value.on
            VoiceHub.standOn = on
            if (effectiveWakeOn(setting.wakeWordEnabled, on)) {
                if (appVisible) sync(appVisible)
            } else {
                listening.wakeToggled(false, paired = true, micGranted = true)
            }
        }

        /** What the phone does while the app is on screen (its openListening). */
        fun sync(appVisible: Boolean = true) {
            val on = controller.state.value.on
            listening.sync(
                paired = true,
                wakeEnabled = effectiveWakeOn(setting.wakeWordEnabled, on),
                micGranted = true,
                appVisible = appVisible,
                scope = effectiveScope(setting.listenScope, on),
            )
        }

        /** What the phone does when it leaves the screen: the stand leaves, listening follows the owner's scope, and the
         *  stand's change is answered while the app is away. */
        fun hidden() {
            controller.send(StandEvent.AppHidden)
            listening.hidden(appVisible = false, scope = setting.listenScope)
            standChanged(appVisible = false)
        }

        /** What the phone does when it comes back to the screen. */
        fun foregrounded() {
            controller.send(StandEvent.AppVisible)
            sync()
        }
    }

    @Test
    fun theStandStartsTheWakeWordWhenTheSettingIsOffAndLeavingStopsIt() = runTest {
        val flow = Flow(VoiceSettings(wakeWordEnabled = false))
        flow.start(this)
        flow.controller.send(StandEvent.AppVisible)
        flow.sync()
        assertEquals("with the setting off and no stand nothing listens", 0, flow.voice.starts)
        assertFalse(flow.voice.listens)
        flow.controller.send(StandEvent.Button)
        assertTrue(flow.controller.state.value.on)
        flow.standChanged()
        assertEquals(1, flow.voice.starts)
        assertTrue("the stand's wake word reaches the microphone, whatever the setting says", flow.voice.listens)
        flow.controller.send(StandEvent.Back)
        assertFalse(flow.controller.state.value.on)
        flow.standChanged()
        assertEquals(1, flow.voice.stops)
        assertFalse("leaving the stand returns to the setting", flow.voice.listens)
    }

    @Test
    fun theAppGoingAwayEndsTheStandAndLeavesTheWakeWordToTheSetting() = runTest {
        val always = Flow(VoiceSettings(listenScope = ListenScope.Always))
        always.start(this)
        always.controller.send(StandEvent.AppVisible)
        always.sync()
        always.controller.send(StandEvent.Button)
        assertTrue(always.controller.state.value.on)
        always.hidden()
        assertFalse("the app going away ends the stand", always.controller.state.value.on)
        assertEquals("the scope 'always' keeps the wake word with the screen off", 0, always.voice.stops)
        assertTrue(always.voice.listens)

        val onScreen = Flow(VoiceSettings(listenScope = ListenScope.ForegroundOnly))
        onScreen.start(this)
        onScreen.controller.send(StandEvent.AppVisible)
        onScreen.sync()
        onScreen.controller.send(StandEvent.Button)
        onScreen.hidden()
        assertFalse("the app going away ends the stand", onScreen.controller.state.value.on)
        assertEquals("the scope 'only on screen' stops it", 1, onScreen.voice.stops)
        assertFalse(onScreen.voice.listens)
    }

    @Test
    fun aStandThatEndsWhileTheAppIsAwayLeavesTheStartToTheNextOpen() = runTest {
        val flow = Flow(VoiceSettings(listenScope = ListenScope.ForegroundOnly))
        flow.start(this)
        flow.controller.send(StandEvent.AppVisible)
        flow.sync()
        assertEquals(1, flow.voice.starts)
        flow.controller.send(StandEvent.Button)
        assertTrue(flow.controller.state.value.on)
        flow.hidden()
        assertFalse("the app going away ends the stand", flow.controller.state.value.on)
        assertEquals("the stop the owner's scope asks for", 1, flow.voice.stops)
        assertEquals("the stand's end never starts the service from the background", 1, flow.voice.starts)
        flow.foregrounded()
        assertEquals("the next open starts it again with the stand off", 2, flow.voice.starts)
        assertTrue(flow.voice.listens)
        assertFalse("the stand stays off", flow.controller.state.value.on)
    }
}