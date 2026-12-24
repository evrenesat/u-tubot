package dev.utubot.phone.voice

import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.launch
import kotlinx.coroutines.test.UnconfinedTestDispatcher
import kotlinx.coroutines.test.runTest
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Before
import org.junit.Test

/** The question a page missed while it was away, the window it waits in for one that comes back, and the gap before one that is attaching. */
@OptIn(ExperimentalCoroutinesApi::class)
class VoiceHubTranscriptTest {
    /** Drops whatever the hub kept, so a test starts and ends with no page and no kept text. */
    private fun reset() {
        VoiceHub.pageAttached = false
        VoiceHub.takePending(0L)
    }

    @Before
    @After
    fun resetHub() = reset()

    @Test
    fun aQuestionWithNoPageReachesAPageThatAttachesInsideTheWindow() = runTest {
        VoiceHub.transcribed("what is this")
        VoiceHub.pageAttached = true
        assertEquals("what is this", VoiceHub.takePending(System.currentTimeMillis()))
        assertNull("it reaches the page once", VoiceHub.takePending(System.currentTimeMillis()))
    }

    @Test
    fun aQuestionWithNoPageDoesNotReachAPageThatAttachesAfterTheWindow() = runTest {
        VoiceHub.transcribed("what is this")
        val late = System.currentTimeMillis() + TRANSCRIPT_KEEP_MS + 1
        assertNull(VoiceHub.takePending(late))
        assertNull(VoiceHub.takePending(System.currentTimeMillis()))
    }

    @Test
    fun aQuestionWithAPageAttachedGoesToThePageAndIsNotKept() = runTest {
        val seen = mutableListOf<String>()
        val collector = launch(UnconfinedTestDispatcher(testScheduler)) { VoiceHub.transcripts.collect { seen += it } }
        VoiceHub.pageAttached = true
        VoiceHub.transcribed("what is this")
        collector.cancel()
        assertEquals(listOf("what is this"), seen)
        assertNull(VoiceHub.takePending(System.currentTimeMillis()))
    }

    @Test
    fun aQuestionWhileThePageIsAttachedButNotCollectingYetIsKept() = runTest {
        VoiceHub.pageAttached = true
        VoiceHub.transcribed("what is this")
        assertEquals("what is this", VoiceHub.takePending(System.currentTimeMillis()))
    }

    @Test
    fun aKeptQuestionIsHandedOverWhenAPageStartsCollecting() = runTest {
        VoiceHub.transcribed("what is this")
        val seen = mutableListOf<String>()
        val collector = launch(UnconfinedTestDispatcher(testScheduler)) { VoiceHub.transcripts.collect { seen += it } }
        collector.cancel()
        assertEquals(listOf("what is this"), seen)
        assertNull("it is handed over once", VoiceHub.takePending(System.currentTimeMillis()))
    }
}
