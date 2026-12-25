package dev.utubot.phone.net

import org.junit.Assert.assertEquals
import org.junit.Test
import java.io.File

/** The native screen model is gone for good: no source of the phone app names it or calls the endpoints it used. */
class NoLegacyScreenClientTest {
    private val banned = Regex("v1/me/screen|PhoneModel|AskStore")
    private val skipDirs = setOf("build", ".gradle", ".git")
    private val sourceRoots = listOf("app/src/main", "phone/app/src/main")

    private fun mainSources(): File {
        var dir: File? = File(System.getProperty("user.dir")).absoluteFile
        while (dir != null) {
            val here = dir
            sourceRoots.map { File(here, it) }.firstOrNull { it.isDirectory }?.let { return it }
            dir = dir.parentFile
        }
        error("phone app sources not found from ${System.getProperty("user.dir")}")
    }

    @Test
    fun noLegacyScreenClientLeftInThePhoneApp() {
        val hits = mainSources().walkTopDown().onEnter { d -> d.name !in skipDirs }.filter { it.isFile }
            .filter { it.length() < MAX_TEXT_BYTES }
            .filter { f -> runCatching { banned.containsMatchIn(f.readText()) }.getOrDefault(false) }
            .map { it.name }
            .toList()
        assertEquals("files that still hold the native screen client", emptyList<String>(), hits)
    }

    private companion object {
        const val MAX_TEXT_BYTES = 2_000_000L
    }
}