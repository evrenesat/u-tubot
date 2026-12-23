package dev.utubot.phone

import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

/**
 * The module names the JDK it compiles with. Without a toolchain Gradle compiles with the JVM that runs the build, and
 * on a runner whose PATH carries only a JRE that JVM has no javac: every compile task then fails with "does not provide
 * the required capabilities: [JAVA_COMPILER]". The pinned level must also be able to produce the bytecode the module
 * asks for. Neither the CI phone job nor `scripts/check.sh --heavy` notices a lost pin, so this test does.
 */
class BuildToolchainTest {
    private val pinnedJdks = Regex("""(?:jvmToolchain\(|JavaLanguageVersion\.of\()(\d+)""")
    private val javaTarget = Regex("""targetCompatibility\s*=\s*JavaVersion\.VERSION_(\d+)""")
    private val userDir: String get() = System.getProperty("user.dir").orEmpty()

    private fun buildFile(): File {
        var dir: File? = File(userDir).absoluteFile
        while (dir != null) {
            val here = dir
            listOf(File(here, "build.gradle.kts"), File(here, "app/build.gradle.kts")).firstOrNull { it.isFile }
                ?.let { return it }
            dir = dir.parentFile
        }
        error("phone build file not found from $userDir")
    }

    @Test
    fun theModuleCompilesWithAPinnedJdk() {
        val script = buildFile().readText()
        val pins = pinnedJdks.findAll(script).map { it.groupValues[1].toInt() }.toList()
        val target = javaTarget.find(script)?.groupValues?.get(1)?.toInt()
        assertNotNull("no Java toolchain is pinned, so Gradle would compile with the JVM that runs the build", pins.firstOrNull())
        assertNotNull("compileOptions no longer states a targetCompatibility", target)
        assertTrue("the pinned JDK ${pins.minOf { it }} cannot produce the Java $target bytecode the module asks for", pins.minOf { it } >= target!!)
    }
}