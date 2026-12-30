package dev.utubot.phone.voice

import dev.utubot.phone.net.Spoken
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.launch
import kotlinx.coroutines.test.UnconfinedTestDispatcher
import kotlinx.coroutines.test.runTest
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

/** The question a page missed while it was away, the window it waits in for one that comes back, and the gap before one that is attaching. */
@OptIn(ExperimentalCoroutinesApi::class)
class VoiceHubTranscriptTest {
    /** Drops whatever the hub kept, so a test starts and ends with no page and no kept text. */
    private fun reset() {
        VoiceHub.pageAttached = false
        VoiceHub.takePending(0L)
        VoiceHub.onset.clear()
    }

    @Before
    @After
    fun resetHub() = reset()

    @Test
    fun aQuestionWithNoPageReachesAPageThatAttachesInsideTheWindow() = runTest {
        VoiceHub.transcribed(Spoken("what is this"))
        VoiceHub.pageAttached = true
        assertEquals(SpokenText("what is this", null), VoiceHub.takePending(System.currentTimeMillis()))
        assertNull("it reaches the page once", VoiceHub.takePending(System.currentTimeMillis()))
    }

    @Test
    fun aQuestionWithNoPageDoesNotReachAPageThatAttachesAfterTheWindow() = runTest {
        VoiceHub.transcribed(Spoken("what is this"))
        val late = System.currentTimeMillis() + TRANSCRIPT_KEEP_MS + 1
        assertNull(VoiceHub.takePending(late))
        assertNull(VoiceHub.takePending(System.currentTimeMillis()))
    }

    @Test
    fun aQuestionWithAPageAttachedGoesToThePageAndIsNotKept() = runTest {
        val seen = mutableListOf<SpokenText>()
        val collector = launch(UnconfinedTestDispatcher(testScheduler)) { VoiceHub.transcripts.collect { seen += it } }
        VoiceHub.pageAttached = true
        VoiceHub.transcribed(Spoken("what is this"))
        collector.cancel()
        assertEquals(listOf(SpokenText("what is this", null)), seen)
        assertNull(VoiceHub.takePending(System.currentTimeMillis()))
    }

    @Test
    fun aQuestionWhileThePageIsAttachedButNotCollectingYetIsKept() = runTest {
        VoiceHub.pageAttached = true
        VoiceHub.transcribed(Spoken("what is this"))
        assertEquals(SpokenText("what is this", null), VoiceHub.takePending(System.currentTimeMillis()))
    }

    @Test
    fun aKeptQuestionKeepsTheLanguageItWasHeardIn() = runTest {
        VoiceHub.transcribed(Spoken("Bu köprü neden önemli?", "tr"))
        VoiceHub.pageAttached = true
        assertEquals(SpokenText("Bu köprü neden önemli?", null, "tr"), VoiceHub.takePending(System.currentTimeMillis()))
    }

    @Test
    fun aKeptQuestionIsHandedOverWhenAPageStartsCollecting() = runTest {
        VoiceHub.transcribed(Spoken("what is this"))
        val seen = mutableListOf<SpokenText>()
        val collector = launch(UnconfinedTestDispatcher(testScheduler)) { VoiceHub.transcripts.collect { seen += it } }
        collector.cancel()
        assertEquals(listOf(SpokenText("what is this", null)), seen)
        assertNull("it is handed over once", VoiceHub.takePending(System.currentTimeMillis()))
    }

    @Test
    fun aQuestionCarriesTheOnsetMarkedForItsTurn() = runTest {
        VoiceHub.onset.mark(VoiceHub.onset.nowMs() - 2_400L, "wake")
        val seen = mutableListOf<SpokenText>()
        val collector = launch(UnconfinedTestDispatcher(testScheduler)) { VoiceHub.transcripts.collect { seen += it } }
        VoiceHub.pageAttached = true
        VoiceHub.transcribed(Spoken("what is this"))
        collector.cancel()
        val onset = seen.single().onset!!
        assertEquals("wake", onset.source)
        assertTrue(onset.agoMs >= 2_400L)
    }
}
