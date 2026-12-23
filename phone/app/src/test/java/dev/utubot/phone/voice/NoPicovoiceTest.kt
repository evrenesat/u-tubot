package dev.utubot.phone.voice

import org.junit.Assert.assertEquals
import org.junit.Test
import java.io.File

/** Picovoice is gone for good: no source, resource, build file or document of the phone app names it. */
class NoPicovoiceTest {
    private val banned = Regex("picovoice|porcupine|\\.ppn", RegexOption.IGNORE_CASE)
    private val skipDirs = setOf("build", ".gradle", ".git", "node_modules")

    private fun repoRoot(): File {
        var dir: File? = File(System.getProperty("user.dir")).absoluteFile
        while (dir != null && !File(dir, "phone/app").isDirectory) dir = dir.parentFile
        return dir ?: error("repository root not found from ${System.getProperty("user.dir")}")
    }

    @Test
    fun noPicovoiceSymbolLeftInThePhoneAppOrItsPlanDocs() {
        val root = repoRoot()
        val roots = listOf(File(root, "phone"), File(root, "ai/VOICE_CONTROL_PLAN.md"), File(root, "ai/CONTRACT.md"))
        val self = File(root, "phone/app/src/test/java/dev/utubot/phone/voice/NoPicovoiceTest.kt").canonicalPath
        val hits = roots.flatMap { it.walkTopDown().onEnter { d -> d.name !in skipDirs }.filter { f -> f.isFile } }
            .filter { it.canonicalPath != self && it.length() < MAX_TEXT_BYTES }
            .filter { f -> !f.name.endsWith(".onnx") && !f.name.endsWith(".jar") && !f.name.endsWith(".wav") && !f.name.endsWith(".png") }
            .filter { f -> runCatching { banned.containsMatchIn(f.readText()) }.getOrDefault(false) }
            .map { it.relativeTo(root).path }
        assertEquals("files that still name Picovoice or Porcupine", emptyList<String>(), hits)
    }

    private companion object {
        const val MAX_TEXT_BYTES = 2_000_000L
    }
}
