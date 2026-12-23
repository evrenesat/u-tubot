package dev.utubot.phone.markdown

import org.junit.Assert.assertEquals
import org.junit.Test

class MarkdownTest {
    @Test
    fun blocksOfAnAnswer() {
        val blocks = parseMarkdown("# Title\n\nA first\nline.\n\n- one\n* two\n2. second\n> quoted\n```\ncode **x**\n```")

        assertEquals(
            listOf(
                Block.Heading(1, "Title"),
                Block.Paragraph("A first line."),
                Block.Bullet("one"),
                Block.Bullet("two"),
                Block.Numbered("2", "second"),
                Block.Quote("quoted"),
                Block.Code("code **x**"),
            ),
            blocks,
        )
    }

    @Test
    fun inlineBoldItalicCode() {
        assertEquals(
            listOf(
                Span("It is "),
                Span("bold", bold = true),
                Span(" and "),
                Span("italic", italic = true),
                Span(" with "),
                Span("code", code = true),
                Span("."),
            ),
            parseInline("It is **bold** and *italic* with `code`."),
        )
    }

    @Test
    fun unclosedMarkersStayPlain() {
        assertEquals(listOf(Span("a * b and `c")), parseInline("a * b and `c"))
    }

    @Test
    fun unclosedCodeFenceStillShowsItsText() {
        assertEquals(listOf(Block.Code("left open")), parseMarkdown("```\nleft open"))
    }
}
