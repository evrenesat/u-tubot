package dev.utubot.phone.update

import java.io.File
import javax.xml.parsers.DocumentBuilderFactory
import org.w3c.dom.Element

/** The phone's resource strings, read from `res/values/strings.xml`, so the pure text functions are tested with the real copy. */
object UpdateStringsXml {
    fun values(): Map<String, String> {
        val file = generateSequence(File(System.getProperty("user.dir")).absoluteFile) { it.parentFile }
            .map { File(it, "phone/app/src/main/res/values/strings.xml") }
            .firstOrNull { it.isFile }
            ?: error("phone/app/src/main/res/values/strings.xml not found")
        val nodes = DocumentBuilderFactory.newInstance().newDocumentBuilder().parse(file).getElementsByTagName("string")
        val out = mutableMapOf<String, String>()
        for (i in 0 until nodes.length) {
            val node = nodes.item(i) as Element
            out[node.getAttribute("name")] = node.textContent
        }
        return out
    }

    private fun value(name: String): String = values()[name] ?: error("strings.xml has no $name")

    fun ready(): ReadyStrings =
        ReadyStrings(value("update_ready_with_notes"), value("update_ready_no_notes"))

    fun whatsNew(): WhatsNewStrings =
        WhatsNewStrings(
            value("update_installed"),
            value("update_available"),
            value("update_no_notes"),
        )
}
