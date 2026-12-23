package dev.utubot.phone.markdown

sealed interface Block {
    data class Heading(val level: Int, val text: String) : Block
    data class Paragraph(val text: String) : Block
    data class Bullet(val text: String) : Block
    data class Numbered(val number: String, val text: String) : Block
    data class Quote(val text: String) : Block
    data class Code(val text: String) : Block
}

fun parseMarkdown(source: String): List<Block> {
    val blocks = mutableListOf<Block>()
    val paragraph = StringBuilder()
    val code = StringBuilder()
    var inCode = false

    fun flush() {
        if (paragraph.isNotEmpty()) {
            blocks += Block.Paragraph(paragraph.toString().trim())
            paragraph.clear()
        }
    }

    for (raw in source.replace("\r\n", "\n").lines()) {
        val line = raw.trimEnd()
        if (line.trimStart().startsWith("```")) {
            if (inCode) {
                blocks += Block.Code(code.toString().trimEnd('\n'))
                code.clear()
                inCode = false
            } else {
                flush()
                inCode = true
            }
            continue
        }
        if (inCode) {
            code.append(raw).append('\n')
            continue
        }
        val trimmed = line.trim()
        when {
            trimmed.isEmpty() -> flush()
            trimmed.startsWith("#") -> {
                flush()
                val level = trimmed.takeWhile { it == '#' }.length.coerceAtMost(6)
                blocks += Block.Heading(level, trimmed.drop(level).trim())
            }
            trimmed.startsWith("- ") || trimmed.startsWith("* ") -> {
                flush()
                blocks += Block.Bullet(trimmed.drop(2).trim())
            }
            NUMBERED.matches(trimmed) -> {
                flush()
                val match = NUMBERED.find(trimmed)!!
                blocks += Block.Numbered(match.groupValues[1], match.groupValues[2])
            }
            trimmed.startsWith(">") -> {
                flush()
                blocks += Block.Quote(trimmed.drop(1).trim())
            }
            else -> {
                if (paragraph.isNotEmpty()) paragraph.append(' ')
                paragraph.append(trimmed)
            }
        }
    }
    if (inCode && code.isNotEmpty()) blocks += Block.Code(code.toString().trimEnd('\n'))
    flush()
    return blocks
}

private val NUMBERED = Regex("""^(\d+)[.)]\s+(.*)$""")

data class Span(val text: String, val bold: Boolean = false, val italic: Boolean = false, val code: Boolean = false)

fun parseInline(text: String): List<Span> {
    val spans = mutableListOf<Span>()
    val plain = StringBuilder()
    var i = 0

    fun flushPlain() {
        if (plain.isNotEmpty()) {
            spans += Span(plain.toString())
            plain.clear()
        }
    }

    while (i < text.length) {
        val rest = text.substring(i)
        val marker = when {
            rest.startsWith("**") -> "**"
            rest.startsWith("__") -> "__"
            rest.startsWith("`") -> "`"
            rest.startsWith("*") -> "*"
            rest.startsWith("_") -> "_"
            else -> null
        }
        val close = marker?.let { m -> text.indexOf(m, i + m.length).takeIf { it > i + m.length } }
        if (marker != null && close != null) {
            flushPlain()
            val inner = text.substring(i + marker.length, close)
            spans += when (marker) {
                "**", "__" -> Span(inner, bold = true)
                "`" -> Span(inner, code = true)
                else -> Span(inner, italic = true)
            }
            i = close + marker.length
        } else {
            plain.append(text[i])
            i++
        }
    }
    flushPlain()
    return spans
}
