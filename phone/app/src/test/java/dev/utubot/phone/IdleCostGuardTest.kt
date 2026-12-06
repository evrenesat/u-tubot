package dev.utubot.phone

import org.junit.Assert.assertEquals
import org.junit.Test
import java.io.File
import kotlin.io.path.createTempDirectory

/**
 * Battery guard (plan phone-battery-wakeword.md, section B): every background loop of the phone app and of the phone page
 * is listed in idle-inventory.txt with what it is and when it stops. A new loop fails here until it is added.
 * Regenerate the list with `python3 phone/scripts/idle-inventory.py` after a change that adds or removes a loop.
 */
class IdleCostGuardTest {
    private class Probe(val name: String, val rx: Regex, val inLoopOnly: Boolean = false)

    @Test
    fun phoneAppLoopsMatchTheBatteryInventory() {
        val src = File(System.getProperty("phone.src") ?: error("system property phone.src is not set"))
        val found = scanTree(src, ".kt", KOTLIN, "import ") { "phone|${it.relativeTo(src).invariantPath()}" }
        assertEquals("", problems(found, inventory("phone")).joinToString("\n"))
    }

    @Test
    fun phonePageLoopsMatchTheBatteryInventory() {
        val src = File(System.getProperty("page.src") ?: error("system property page.src is not set"))
        val found = scanTree(src, ".js", PAGE, null) { "page|${it.name}" }
        assertEquals("", problems(found, inventory("page")).joinToString("\n"))
    }

    @Test
    fun aNewLoopInAPhoneFileIsReported() {
        val root = createTempDirectory("idle-probe").toFile()
        val file = File(root, "Probe.kt")
        file.writeText("class Probe {\n    suspend fun run() {\n        while (true) { delay(1000) }\n    }\n}\n")
        val issues = problems(scanTree(root, ".kt", KOTLIN, "import ") { "phone|${it.name}" }, emptyMap())
        assertEquals(2, issues.size)
        assertEquals(issues.toSet().size, issues.size)
        assertEquals(true, issues.all { it.startsWith("New background loop in Probe.kt: add it to the battery inventory (idle-inventory.txt) and say when it stops.") })
        root.deleteRecursively()
    }

    @Test
    fun scannerCountsALoopWithADelayInside() {
        val lines = listOf("        while (true) { delay(1000) }", "        delay(5)", "val x = 1 // while (true)")
        val counts = scanLines(lines, KOTLIN, "import ")
        assertEquals(1, counts["while (true)"])
        assertEquals(1, counts["delay("])
    }

    private fun inventory(domain: String): Map<String, Int> {
        val text = javaClass.getResource("/idle-inventory.txt")?.readText() ?: error("idle-inventory.txt is missing")
        return text.lines().filter { it.isNotBlank() && !it.startsWith("#") }.map { it.split("|") }
            .filter { it[0] == domain }
            .associate { (d, file, probe, count) -> "$d|$file|$probe" to count.toInt() }
    }

    private fun problems(found: Map<String, Int>, inventory: Map<String, Int>): List<String> {
        val out = mutableListOf<String>()
        for ((key, n) in found.toSortedMap()) {
            val known = inventory[key] ?: 0
            val (domain, file, probe) = key.split("|")
            if (n > known) {
                out += "New background loop in $file: add it to the battery inventory (idle-inventory.txt) and say when it stops. " +
                    "($domain $probe: $known in the inventory, $n now)"
            } else if (n < known) {
                out += "Battery inventory is out of date for $file: $probe is $n, the inventory says $known. " +
                    "Run python3 phone/scripts/idle-inventory.py"
            }
        }
        for ((key, known) in inventory.toSortedMap()) {
            if (key !in found) {
                val (_, file, probe) = key.split("|")
                out += "Battery inventory is out of date for $file: $probe is gone (the inventory says $known). " +
                    "Run python3 phone/scripts/idle-inventory.py"
            }
        }
        return out
    }

    private fun scanTree(base: File, suffix: String, probes: List<Probe>, skipPrefix: String?, key: (File) -> String): Map<String, Int> {
        val out = mutableMapOf<String, Int>()
        base.walkTopDown().filter { it.isFile && it.name.endsWith(suffix) }.forEach { file ->
            val counts = scanLines(file.readLines(), probes, skipPrefix)
            for ((probe, n) in counts) out["${key(file)}|$probe"] = n
        }
        return out
    }

    private fun scanLines(lines: List<String>, probes: List<Probe>, skipPrefix: String?): Map<String, Int> {
        val counts = mutableMapOf<String, Int>()
        val stack = ArrayDeque<Boolean>()
        for (raw in lines) {
            val code = raw.substringBefore("//").trim()
            val opensLoop = LOOP_WORD.containsMatchIn(code)
            val inLoop = opensLoop || stack.any { it }
            if (skipPrefix == null || !code.startsWith(skipPrefix)) {
                for (p in probes) {
                    if (p.rx.containsMatchIn(code) && (inLoop || !p.inLoopOnly)) counts.merge(p.name, 1, Int::plus)
                }
            }
            for (ch in code) {
                if (ch == '{') stack.addLast(opensLoop) else if (ch == '}' && stack.isNotEmpty()) stack.removeLast()
            }
        }
        return counts
    }

    private fun File.invariantPath(): String = path.replace(File.separatorChar, '/')

    private companion object {
        val LOOP_WORD = Regex("""\b(while|for|do)\b""")

        val KOTLIN = listOf(
            Probe("while (true)", Regex("""\bwhile\s*\(\s*true\s*\)""")),
            Probe("PeriodicWorkRequestBuilder", Regex("""\bPeriodicWorkRequestBuilder\b""")),
            Probe("AlarmManager", Regex("""\bAlarmManager\b""")),
            Probe("WakeLock", Regex("""\bWakeLock\b""")),
            Probe("registerReceiver", Regex("""\bregisterReceiver\b""")),
            Probe("Timer(", Regex("""\bTimer\(""")),
            Probe("postDelayed", Regex("""\bpostDelayed\b""")),
            Probe("delay(", Regex("""\bdelay\("""), inLoopOnly = true),
        )

        val PAGE = listOf(
            Probe("setInterval", Regex("""\bsetInterval\b""")),
            Probe("wait_ms", Regex("""\bwait_ms\b""")),
            Probe("EventSource", Regex("""\bEventSource\b""")),
            Probe("WebSocket", Regex("""\bWebSocket\b""")),
            Probe("setTimeout(", Regex("""\bsetTimeout\("""), inLoopOnly = true),
        )
    }
}
