package dev.utubot.phone.net

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class EnrollLinkTest {
    @Test
    fun enrollLinkNeedsTheEnrollPathAndAToken() {
        assertEquals("https://utubot.example.com/enroll/etrk_abc", enrollLink("https://utubot.example.com/enroll/etrk_abc")!!.toString())
        assertNull(enrollLink("https://utubot.example.com/setup.json"))
        assertNull(enrollLink("https://utubot.example.com/enroll/"))
        assertNull(enrollLink("123456"))
    }

    @Test
    fun serverOfKeepsAPathPrefixAndDropsTheToken() {
        assertEquals("https://utubot.example.com/", serverOf(enrollLink("https://utubot.example.com/enroll/etrk_abc")!!).toString())
        assertEquals("https://host.example.com/u/", serverOf(enrollLink("https://host.example.com/u/enroll/etrk_abc")!!).toString())
    }

    @Test
    fun bareHostsDefaultToHttps() {
        assertEquals("https://utubot.example.com/", UtubotApi.parseBaseUrl("utubot.example.com")!!.toString())
        assertEquals("https://127.0.0.1:8790/", UtubotApi.parseBaseUrl("127.0.0.1:8790")!!.toString())
    }
}
