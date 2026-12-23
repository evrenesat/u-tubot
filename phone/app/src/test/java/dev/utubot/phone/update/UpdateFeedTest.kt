package dev.utubot.phone.update

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test

class UpdateFeedTest {
    private val sha = "a".repeat(64)

    private fun feed(
        pkg: String = "dev.utubot.phone",
        code: String = "11",
        file: String = "utubot-phone-0.3.8.apk",
        sha256: String = sha,
        size: String = "31316901",
    ) = """{"package":"$pkg","versionCode":$code,"versionName":"0.3.8","file":"$file","sha256":"$sha256","size":$size}"""

    @Test
    fun validFeedIsParsed() {
        val parsed = parseUpdateFeed(feed())
        assertEquals(11, parsed.versionCode)
        assertEquals("0.3.8", parsed.versionName)
        assertEquals("utubot-phone-0.3.8.apk", parsed.file)
        assertEquals(31316901L, parsed.size)
    }

    @Test
    fun badJsonIsRefused() {
        assertThrows(BadFeedException::class.java) { parseUpdateFeed("{not json") }
        assertThrows(BadFeedException::class.java) { parseUpdateFeed("[]") }
    }

    @Test
    fun missingFieldIsRefused() {
        assertThrows(BadFeedException::class.java) {
            parseUpdateFeed("""{"package":"dev.utubot.phone","versionName":"0.3.8","file":"a.apk","sha256":"$sha","size":5}""")
        }
    }

    @Test
    fun wrongPackageIsRefused() {
        assertThrows(BadFeedException::class.java) { parseUpdateFeed(feed(pkg = "dev.utubot.tv")) }
    }

    @Test
    fun pathLikeFileNameIsRefused() {
        assertThrows(BadFeedException::class.java) { parseUpdateFeed(feed(file = "../x.apk")) }
        assertThrows(BadFeedException::class.java) { parseUpdateFeed(feed(file = "sub/x.apk")) }
    }

    @Test
    fun malformedHashAndSizeAreRefused() {
        assertThrows(BadFeedException::class.java) { parseUpdateFeed(feed(sha256 = "xyz")) }
        assertThrows(BadFeedException::class.java) { parseUpdateFeed(feed(size = "0")) }
        assertThrows(BadFeedException::class.java) { parseUpdateFeed(feed(size = "\"5\"")) }
    }

    @Test
    fun versionCodeMustBePositiveInt() {
        assertThrows(BadFeedException::class.java) { parseUpdateFeed(feed(code = "0")) }
        assertThrows(BadFeedException::class.java) { parseUpdateFeed(feed(code = "99999999999")) }
    }

    @Test
    fun versionCompareLowerEqualHigherAndHuge() {
        val f = parseUpdateFeed(feed(code = "11"))
        assertFalse(isNewer(f, 12))
        assertFalse(isNewer(f, 11))
        assertTrue(isNewer(f, 10))
        val huge = parseUpdateFeed(feed(code = Int.MAX_VALUE.toString()))
        assertTrue(isNewer(huge, 9))
        assertFalse(isNewer(huge, Int.MAX_VALUE))
    }
}
