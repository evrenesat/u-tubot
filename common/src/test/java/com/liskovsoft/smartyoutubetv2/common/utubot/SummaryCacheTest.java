package com.liskovsoft.smartyoutubetv2.common.utubot;

import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.Summary;

import org.junit.Test;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertSame;

public class SummaryCacheTest {
    private static final String VIDEO = "aaaaaaaaaaa";
    private static final String OTHER = "bbbbbbbbbbb";
    private static final String PANEL = "panel";

    private static Summary ready(String text) {
        Summary summary = new Summary();
        summary.status = "ready";
        summary.text = text;
        return summary;
    }

    @Test
    public void aReadySummaryIsHitByVideoAndPrompt() {
        SummaryCache cache = new SummaryCache(10);
        Summary summary = ready("one");

        cache.put(VIDEO, PANEL, summary);

        assertSame(summary, cache.get(VIDEO, PANEL));
    }

    @Test
    public void aMissIsForAnotherVideoOrAnotherPrompt() {
        SummaryCache cache = new SummaryCache(10);
        cache.put(VIDEO, PANEL, ready("one"));

        assertNull(cache.get(OTHER, PANEL));
        assertNull(cache.get(VIDEO, "builtin/tldr"));
        assertNull(cache.get(VIDEO, null));
    }

    @Test
    public void aTransientOrPendingAnswerIsNotKept() {
        SummaryCache cache = new SummaryCache(10);
        Summary pending = new Summary();
        Summary delayed = ready("x");
        delayed.status = "pending";
        delayed.transcriptStatus = "delayed";
        Summary failed = new Summary();
        failed.status = "failed";

        cache.put(VIDEO, PANEL, pending);
        cache.put(OTHER, PANEL, delayed);
        cache.put(VIDEO, "builtin/tldr", failed);

        assertEquals(0, cache.size());
    }

    @Test
    public void theLeastRecentlyUsedEntryIsEvictedFirst() {
        SummaryCache cache = new SummaryCache(2);
        cache.put("aaaaaaaaaaa", PANEL, ready("a"));
        cache.put("bbbbbbbbbbb", PANEL, ready("b"));
        cache.get("aaaaaaaaaaa", PANEL);

        cache.put("ccccccccccc", PANEL, ready("c"));

        assertEquals(2, cache.size());
        assertNull(cache.get("bbbbbbbbbbb", PANEL));
        assertEquals("a", cache.get("aaaaaaaaaaa", PANEL).text);
        assertEquals("c", cache.get("ccccccccccc", PANEL).text);
    }

    @Test
    public void theSizeLimitIsTheNamedConstant() {
        SummaryCache cache = new SummaryCache(SummaryCache.MAX_ENTRIES);

        for (int i = 0; i < SummaryCache.MAX_ENTRIES + 1; i++) {
            cache.put("v" + i, PANEL, ready("t" + i));
        }

        assertEquals(SummaryCache.MAX_ENTRIES, cache.size());
        assertNull(cache.get("v0", PANEL));
        assertEquals("t" + SummaryCache.MAX_ENTRIES, cache.get("v" + SummaryCache.MAX_ENTRIES, PANEL).text);
    }

    @Test
    public void aRetryDropsEverySummaryOfItsVideoOnly() {
        SummaryCache cache = new SummaryCache(10);
        cache.put(VIDEO, PANEL, ready("one"));
        cache.put(VIDEO, "builtin/tldr", ready("two"));
        cache.put(OTHER, PANEL, ready("three"));

        cache.removeVideo(VIDEO);

        assertNull(cache.get(VIDEO, PANEL));
        assertNull(cache.get(VIDEO, "builtin/tldr"));
        assertEquals("three", cache.get(OTHER, PANEL).text);
    }

    @Test
    public void aPromptOrConnectionChangeClearsEverything() {
        SummaryCache cache = new SummaryCache(10);
        cache.put(VIDEO, PANEL, ready("one"));
        cache.put(OTHER, PANEL, ready("two"));

        cache.clear();

        assertEquals(0, cache.size());
        assertNull(cache.get(VIDEO, PANEL));
    }
}
