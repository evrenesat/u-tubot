package dev.utubot.phone.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import dev.utubot.phone.markdown.Block
import dev.utubot.phone.markdown.Span
import dev.utubot.phone.markdown.parseInline
import dev.utubot.phone.markdown.parseMarkdown

@Composable
fun Markdown(source: String, modifier: Modifier = Modifier) {
    Column(modifier = modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(6.dp)) {
        parseMarkdown(source).forEach { block ->
            when (block) {
                is Block.Heading -> Text(
                    inline(block.text),
                    style = if (block.level <= 2) MaterialTheme.typography.titleMedium else MaterialTheme.typography.titleSmall,
                )
                is Block.Paragraph -> Text(inline(block.text), style = MaterialTheme.typography.bodyMedium)
                is Block.Quote -> Text(
                    inline(block.text),
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.padding(start = 12.dp),
                )
                is Block.Bullet -> Row {
                    Text("•  ", style = MaterialTheme.typography.bodyMedium)
                    Text(inline(block.text), style = MaterialTheme.typography.bodyMedium)
                }
                is Block.Numbered -> Row {
                    Text("${block.number}.  ", style = MaterialTheme.typography.bodyMedium)
                    Text(inline(block.text), style = MaterialTheme.typography.bodyMedium)
                }
                is Block.Code -> Text(
                    block.text,
                    fontFamily = FontFamily.Monospace,
                    fontSize = 13.sp,
                    textAlign = TextAlign.Start,
                    modifier = Modifier.fillMaxWidth(),
                )
            }
        }
    }
}

private fun inline(text: String): AnnotatedString = buildAnnotatedString {
    parseInline(text).forEach { span -> append(styled(span)) }
}

private fun styled(span: Span): AnnotatedString = buildAnnotatedString {
    when {
        span.code -> withStyle(SpanStyle(fontFamily = FontFamily.Monospace)) { append(span.text) }
        span.bold -> withStyle(SpanStyle(fontWeight = FontWeight.Bold)) { append(span.text) }
        span.italic -> withStyle(SpanStyle(fontStyle = FontStyle.Italic)) { append(span.text) }
        else -> append(span.text)
    }
}
