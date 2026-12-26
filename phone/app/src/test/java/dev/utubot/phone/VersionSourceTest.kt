package dev.utubot.phone

import org.junit.Assert.assertEquals
import org.junit.Test
import java.io.File

/**
 * The phone's version has one source: `phone/phone.version`, one line `<major>.<minor>.<patch>`. The app carries that text
 * as its version name and `major * 10000 + minor * 100 + patch` as its version code, so no build can carry a number the
 * file does not hold. A build named from outside — the release workflow passes the release version as
 * `UTUBOT_VERSION_NAME` — is checked against that name, with the same code rule.
 */
class VersionSourceTest {
    private val releaseVersionEnv = "UTUBOT_VERSION_NAME"
    private val versionFile = "phone/phone.version"
    private val versionName = Regex("""(\d+)\.(\d+)\.(\d+)""")
    private val versionCodeMajorStep = 10_000
    private val versionCodeMinorStep = 100

    private fun repoRoot(): File {
        var dir: File? = File(System.getProperty("user.dir")).absoluteFile
        while (dir != null && !File(dir, "phone/app").isDirectory) dir = dir.parentFile
        return dir ?: error("repository root not found from ${System.getProperty("user.dir")}")
    }

    private fun versionSource(): File {
        val file = File(repoRoot(), versionFile)
        if (!file.isFile) error("$versionFile is missing; it holds one line <major>.<minor>.<patch>")
        return file
    }

    private fun expectedVersionName(): String {
        val override = System.getenv(releaseVersionEnv)?.trim().orEmpty()
        return if (override.isEmpty()) versionSource().readText().trim() else override
    }

    @Test
    fun theAppCarriesTheVersionOfTheVersionFile() {
        val name = expectedVersionName()
        val parts = versionName.find(name) ?: error("'$name' is not <major>.<minor>.<patch>")
        val code =
            parts.groupValues[1].toInt() * versionCodeMajorStep +
                parts.groupValues[2].toInt() * versionCodeMinorStep +
                parts.groupValues[3].toInt()
        assertEquals("the app's version name is not the one $versionFile holds (or the release build's name)", name, BuildConfig.VERSION_NAME)
        assertEquals("the app's version code is not $name derived", code, BuildConfig.VERSION_CODE)
    }
}