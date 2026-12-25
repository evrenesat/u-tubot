package dev.utubot.phone.voice

import dev.utubot.phone.audio.SAMPLE_RATE
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.runTest
import dev.utubot.phone.net.PhoneApi
import dev.utubot.phone.net.Spoken
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder
import kotlin.math.sqrt
import kotlin.random.Random

private const val FRAME_MS_Q = TEST_FRAME_SAMPLES * 1000L / SAMPLE_RATE
private const val XCOVER_FRAME_SAMPLES = 1280
private const val PRE_TRIGGER_MS = 3_000L

private fun voiceResource(name: String): ByteArray =
    (QuietMicrophoneTest::class.java.classLoader.getResource("voice/$name") ?: error("missing test resource voice/$name")).readBytes()

/** The PCM samples of a 16-bit mono WAV written by the test fixtures (the header is 44 bytes). */
private fun pcmOf(wav: ByteArray): ShortArray {
    val buffer = ByteBuffer.wrap(wav).order(ByteOrder.LITTLE_ENDIAN)
    var at = 12
    while (String(wav, at, 4) != "data") at += 8 + buffer.getInt(at + 4)
    val count = buffer.getInt(at + 4) / 2
    return ShortArray(count) { buffer.getShort(at + 8 + it * 2) }
}

private fun rmsOf(samples: ShortArray, from: Int = 0, to: Int = samples.size): Double {
    if (to <= from) return 0.0
    var sum = 0.0
    for (i in from until to) sum += samples[i].toDouble() * samples[i]
    return sqrt(sum / (to - from))
}

/** The loudest one-second window of a WAV's PCM, the number the speech route judges by. */
private fun loudestSecondRms(samples: ShortArray): Double {
    var loudest = 0.0
    var start = 0
    while (start < samples.size) {
        loudest = maxOf(loudest, rmsOf(samples, start, minOf(samples.size, start + SAMPLE_RATE)))
        start += SAMPLE_RATE
    }
    return loudest
}

/** Frames of a fixed-rms noise, shaped like a microphone's: a random sign per sample so the level is the rms. */
private fun noiseFrame(rms: Double, count: Int, random: Random): ShortArray =
    ShortArray(count) { (if (random.nextBoolean()) rms else -rms).toInt().toShort() }

private fun fixtureFrames(name: String, frameSamples: Int): List<ShortArray> {
    val pcm = pcmOf(voiceResource(name))
    return (0 until pcm.size / frameSamples).map { i -> pcm.copyOfRange(i * frameSamples, (i + 1) * frameSamples) }
}

/** The XCover7 wake recording: the rms of each 80 ms frame, measured on the phone (4 Dec). */
private fun xcoverRmsSequence(): List<Double> {
    val text = voiceResource("xcover7-wake-frame-rms.txt").decodeToString()
    return text.lineSequence().filter { it.isNotBlank() && !it.startsWith("#") }
        .flatMap { line -> line.trim().split(Regex("\\s+")).map { it.toDouble() } }
        .toList()
}

@OptIn(ExperimentalCoroutinesApi::class)
class QuietMicrophoneTest {

    @Test
    fun theXCover7WakeFramesCountAsVoiceAtLeastThreeHundredMilliseconds() {
        val rec = PromptRecorder(capS = 60)
        val random = Random(7)
        repeat(3) { rec.processFrame(noiseFrame(5.0, XCOVER_FRAME_SAMPLES, random)) }
        for (rms in xcoverRmsSequence()) rec.processFrame(noiseFrame(rms, XCOVER_FRAME_SAMPLES, random))
        val result = rec.finish(EndReason.USER_DONE)
        assertTrue("the XCover7 speech counts as voice, got ${result.voicedMs} ms", result.voicedMs >= MIN_VOICED_MS)
        assertTrue("the floor is the room, not the speech: ${result.floor}", result.floor < 20)
    }

    @Test
    fun aFixedThresholdWouldHaveSeenNoVoiceInTheXCover7Frames() {
        val frames = xcoverRmsSequence()
        assertTrue("every XCover7 frame is below the old fixed 500", frames.all { it < 500 })
        assertTrue("and the speech peaks above 100", frames.max() > 100)
    }

    @Test
    fun theQuietCapitalRecordingIsSentNormalisedToTheSpeechRoute() = runTest {
        val api = FakeApi()
        val loop = VoiceLoop(this, api, null, FakeSpeaker(), FakeCue(), { 60 }, null, {}, { error(it) })
        loop.tap()
        for (frame in fixtureFrames("speech-capital-quiet.wav", TEST_FRAME_SAMPLES)) loop.onFrame(frame)
        loop.tap()
        advanceUntilIdle()
        assertEquals(1, api.speechCalls)
        val sent = pcmOf(api.lastWav)
        assertTrue("the loudest second is at least 1500 rms, got ${loudestSecondRms(sent)}", loudestSecondRms(sent) >= 1500)
        assertTrue("never clipped past the 16-bit range", sent.all { it.toInt() in Short.MIN_VALUE..Short.MAX_VALUE })
    }

    @Test
    fun theNormalCapitalRecordingIsSentAtUnityGain() = runTest {
        val api = FakeApi()
        val loop = VoiceLoop(this, api, null, FakeSpeaker(), FakeCue(), { 60 }, null, {}, { error(it) })
        loop.tap()
        val original = pcmOf(voiceResource("speech-capital-normal.wav"))
        for (frame in fixtureFrames("speech-capital-normal.wav", TEST_FRAME_SAMPLES)) loop.onFrame(frame)
        loop.tap()
        advanceUntilIdle()
        assertEquals(1, api.speechCalls)
        val sent = pcmOf(api.lastWav)
        assertEquals("the same audio, the same length", original.size, sent.size)
        val gain = loudestSecondRms(sent) / loudestSecondRms(original)
        assertTrue("the loudest second is already near the target, so the gain is about 1x, got $gain", gain in 0.99..1.1)
        assertTrue("never clipped", sent.all { it.toInt() in Short.MIN_VALUE..Short.MAX_VALUE })
    }

    @Test
    fun roomNoiseIsNeverSentAndSaysItHeardNoWords() = runTest {
        val api = FakeApi()
        val errors = mutableListOf<String>()
        val loop = VoiceLoop(this, api, null, FakeSpeaker(), FakeCue(), { 60 }, null, {}, { errors += it })
        loop.tap()
        for (frame in fixtureFrames("room-noise.wav", TEST_FRAME_SAMPLES)) loop.onFrame(frame)
        loop.tap()
        advanceUntilIdle()
        assertEquals("room noise is not sent", 0, api.speechCalls)
        assertEquals(1, errors.size)
        assertTrue("the message names the level and the threshold: ${errors.single()}", errors.single().startsWith("I didn't hear words. Level "))
        assertTrue(errors.single().endsWith("Speak closer or raise Input gain."))
    }

    @Test
    fun aBlankTranscriptSaysItCaughtNoWordsAndAsksNothing() = runTest {
        val api = FakeApi().apply { speechText = "   " }
        val transcripts = mutableListOf<Spoken>()
        val errors = mutableListOf<String>()
        val loop = VoiceLoop(this, api, null, FakeSpeaker(), FakeCue(), { 60 }, null, { transcripts += it }, { errors += it })
        loop.tap()
        repeat(20) { loop.onFrame(ROOM) }
        repeat(40) { loop.onFrame(LOUD) }
        loop.tap()
        advanceUntilIdle()
        assertEquals(1, api.speechCalls)
        assertEquals("no transcript is passed on, so no question is asked", emptyList<Spoken>(), transcripts)
        assertEquals(listOf(NO_WORDS), errors)
    }

    @Test
    fun aWakeStartedRecordingKeepsItsPreRollInTheUpload() = runTest {
        val api = FakeApi()
        val wake = FakeWake()
        val loop = VoiceLoop(this, api, wake, FakeSpeaker(), FakeCue(), { 60 }, null, {}, { error(it) })
        loop.start()
        repeat(3_000 / FRAME_MS_Q.toInt()) { loop.onFrame(ROOM) }
        wake.fire = true
        loop.onFrame(LOUD)
        repeat(2_000 / FRAME_MS_Q.toInt()) { loop.onFrame(LOUD) }
        loop.tap()
        advanceUntilIdle()
        val sentMs = (pcmOf(api.lastWav).size) * 1000L / SAMPLE_RATE
        val expectedMs = (PRE_TRIGGER_MS - WAKE_PHRASE_TRIM_MS) + FRAME_MS_Q + 2_000
        assertTrue("the pre-roll (3 s minus the phrase tail) plus the speech after it, got $sentMs ms", kotlin.math.abs(sentMs - expectedMs) <= 2 * FRAME_MS_Q)
        loop.stop()
    }

    @Test
    fun aNoisyRoomStillEndsWithTheSpeechDetectedAndTheNoiseAlone() {
        val rec = PromptRecorder(capS = 60)
        val random = Random(11)
        repeat(20) { rec.processFrame(noiseFrame(300.0, TEST_FRAME_SAMPLES, random)) }
        repeat(20) { rec.processFrame(noiseFrame(1500.0, TEST_FRAME_SAMPLES, random)) }
        val result = rec.finish(EndReason.USER_DONE)
        val speechMs = 20 * FRAME_MS_Q
        assertTrue("the speech is voiced, got ${result.voicedMs} ms", result.voicedMs >= speechMs - FRAME_MS_Q)
        assertTrue("the noise alone is not voiced, got ${result.voicedMs} ms", result.voicedMs <= speechMs + FRAME_MS_Q)
        assertTrue("the floor is the noise, not the speech: ${result.floor}", result.floor in 250..350)
    }

    @Test
    fun theFloorIsTheTwentiethPercentileWithATinyMinimum() {
        assertEquals(3, noiseFloor(emptyList()))
        assertEquals(3, noiseFloor(listOf(0, 0, 1, 2)))
        assertEquals(9, noiseFloor(List(10) { 9 }))
        assertEquals(3, noiseFloor(listOf(1, 2, 3, 10, 50, 60, 70, 80, 90, 100)))
    }

    @Test
    fun aFrameIsVoicedAtFourTimesTheFloorAndAtLeastForty() {
        assertEquals(40, voiceThreshold(3))
        assertEquals(40, voiceThreshold(9))
        assertEquals(44, voiceThreshold(11))
        assertEquals(12_000, voiceThreshold(3000))
    }

    @Test
    fun theRecordingLogsItsEndAndItsSendingNumbers() = runTest {
        val api = FakeApi()
        val lines = mutableListOf<String>()
        val loop = VoiceLoop(this, api, null, FakeSpeaker(), FakeCue(), { 60 }, null, {}, { error(it) }, log = { lines += it })
        loop.tap()
        repeat(20) { loop.onFrame(ROOM) }
        repeat(40) { loop.onFrame(LOUD) }
        loop.tap()
        advanceUntilIdle()
        val end = lines.single { it.startsWith("recording end ") }
        assertTrue(end, Regex("recording end reason=user ms=\\d+ voicedMs=\\d+ rms=\\d+ floor=\\d+ threshold=\\d+ peak=\\d+ -> sending").matches(end))
        assertTrue(lines.any { Regex("speech: \\d+ chars in \\d+ ms").matches(it) })
    }

    @Test
    fun aDroppedRecordingLogsItsReasonAndNothingIsSent() = runTest {
        val api = FakeApi()
        val lines = mutableListOf<String>()
        val loop = VoiceLoop(this, api, null, FakeSpeaker(), FakeCue(), { 60 }, null, {}, { }, log = { lines += it })
        loop.tap()
        repeat(20) { loop.onFrame(ROOM) }
        loop.tap()
        advanceUntilIdle()
        assertEquals(0, api.speechCalls)
        assertTrue(lines.single { it.startsWith("recording end") }.endsWith("-> dropped:no-voice"))
    }

    @Test
    fun aSpeechErrorIsLogged() = runTest {
        val api = object : PhoneApi by FakeApi() {
            override suspend fun speech(wav: ByteArray, language: String?): Spoken = error("Server error (HTTP 502)")
        }
        val lines = mutableListOf<String>()
        val loop = VoiceLoop(this, api, null, FakeSpeaker(), FakeCue(), { 60 }, null, {}, { }, log = { lines += it })
        loop.tap()
        repeat(20) { loop.onFrame(ROOM) }
        repeat(40) { loop.onFrame(LOUD) }
        loop.tap()
        advanceUntilIdle()
        assertEquals("speech error: Server error (HTTP 502)", lines.last())
    }
}
