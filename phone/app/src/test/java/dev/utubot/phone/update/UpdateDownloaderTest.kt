package dev.utubot.phone.update

import okhttp3.HttpUrl.Companion.toHttpUrl
import okhttp3.OkHttpClient
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.junit.After
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import okio.Buffer
import java.io.IOException
import java.security.MessageDigest

class UpdateDownloaderTest {
    @get:Rule val folder = TemporaryFolder()
    private lateinit var server: MockWebServer
    private val payload = "not really an apk, just bytes".toByteArray()
    private val hash = MessageDigest.getInstance("SHA-256").digest(payload).joinToString("") { "%02x".format(it) }

    @Before
    fun setUp() {
        server = MockWebServer()
        server.start()
    }

    @After
    fun tearDown() {
        server.shutdown()
    }

    private fun feed(sha: String = hash, size: Long = payload.size.toLong()) =
        UpdateFeed(12, "0.3.9", "utubot-phone-0.3.9.apk", sha, size)

    private fun base() = server.url("/").toString().toHttpUrl()

    private fun files(dir: java.io.File): List<String> = dir.list().orEmpty().filter { it != "download.lock" }

    @Test
    fun matchingDownloadIsKeptAndOlderFilesRemoved() {
        val dir = folder.newFolder("updates")
        java.io.File(dir, "utubot-phone-0.3.7.apk").writeText("old")
        server.enqueue(MockResponse().setBody(Buffer().write(payload)))
        val file = UpdateDownloader(OkHttpClient()).download(base(), feed(), dir) {}
        assertArrayEquals(payload, file.readBytes())
        assertEquals(listOf("utubot-phone-0.3.9.apk"), files(dir))
        assertEquals("/app/utubot-phone-0.3.9.apk", server.takeRequest().path)
    }

    @Test
    fun shaMismatchIsRejectedAndTheFileDeleted() {
        val dir = folder.newFolder("updates")
        server.enqueue(MockResponse().setBody(Buffer().write(payload)))
        val wrong = feed(sha = "0".repeat(64))
        assertThrows(IOException::class.java) { UpdateDownloader(OkHttpClient()).download(base(), wrong, dir) {} }
        assertTrue(files(dir).isEmpty())
    }

    @Test
    fun sizeMismatchIsRejectedAndTheFileDeleted() {
        val dir = folder.newFolder("updates")
        server.enqueue(MockResponse().setBody(Buffer().write(payload)))
        assertThrows(IOException::class.java) { UpdateDownloader(OkHttpClient()).download(base(), feed(size = 5L), dir) {} }
        assertTrue(files(dir).isEmpty())
    }

    @Test
    fun cachedFileIsReusedOnlyWhenItMatches() {
        val dir = folder.newFolder("updates")
        java.io.File(dir, "utubot-phone-0.3.9.apk").writeBytes(payload)
        assertTrue(UpdateDownloader(OkHttpClient()).cached(dir, feed()) != null)
        assertFalse(UpdateDownloader(OkHttpClient()).cached(dir, feed(sha = "0".repeat(64))) != null)
    }

    @Test
    fun verifyNamesTheReason() {
        val file = folder.newFile("x.apk").apply { writeBytes(payload) }
        assertEquals(null, UpdateDownloader.verify(file, feed()))
        assertEquals("download size does not match the feed", UpdateDownloader.verify(file, feed(size = 3L)))
    }

    @Test
    fun clearRemovesTheApkOlderFilesAndPartialDownloads() {
        val dir = folder.newFolder("updates")
        java.io.File(dir, "utubot-phone-0.3.9.apk").writeText("new")
        java.io.File(dir, "utubot-phone-0.3.7.apk").writeText("old")
        java.io.File(dir, "utubot-phone-0.3.9.apk.abc123.part").writeText("partial")
        UpdateDownloader.clear(dir)
        assertTrue(files(dir).isEmpty())
    }

    @Test
    fun concurrentDownloadsMakeOneNetworkCall() {
        val dir = folder.newFolder("updates")
        server.enqueue(MockResponse().setBody(Buffer().write(payload)).setBodyDelay(300, java.util.concurrent.TimeUnit.MILLISECONDS))
        val downloader = UpdateDownloader(OkHttpClient())
        val pool = java.util.concurrent.Executors.newFixedThreadPool(2)
        val start = java.util.concurrent.CountDownLatch(1)
        try {
            val results = (1..2).map {
                pool.submit<java.io.File> {
                    start.await()
                    downloader.download(base(), feed(), dir) {}
                }
            }
            start.countDown()
            results.forEach { assertEquals("utubot-phone-0.3.9.apk", it.get(20, java.util.concurrent.TimeUnit.SECONDS).name) }
        } finally {
            pool.shutdown()
        }
        assertEquals("the second caller reuses the verified file instead of fetching again", 1, server.requestCount)
        assertArrayEquals(payload, java.io.File(dir, "utubot-phone-0.3.9.apk").readBytes())
        assertTrue(files(dir).none { it.endsWith(".part") })
    }
}
