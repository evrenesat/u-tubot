package com.liskovsoft.smartyoutubetv2.common.utubot;

import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.Cut;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;

import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

/**
 * A film cut made for another length than this stream's is marked, and still offers Rebuild.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotMenuRebuildTest {
    private static Video film(long releaseMs) {
        UtubotFilmPlay film = new UtubotFilmPlay("tt1", "movie", "tt1", "Heat", null, 0, 0, "https://h/f", "Heat 1080p", 0, 5_000);
        film.setReleaseDurationMs(releaseMs);

        return Video.fromFilm(film);
    }

    private static Cut cut(long durationMs) {
        Cut cut = new Cut();
        cut.durationMs = durationMs;

        return cut;
    }

    @Test
    public void aCutOfAnotherLengthIsMarked() {
        assertTrue(UtubotMenu.isOtherLength(cut(6_000_000), film(5_700_000)));
    }

    @Test
    public void aCutWithinTheFilmToleranceIsNot() {
        assertFalse(UtubotMenu.isOtherLength(cut(5_710_000), film(5_700_000)));
    }

    @Test
    public void anUnknownStreamLengthMarksNothing() {
        assertFalse(UtubotMenu.isOtherLength(cut(6_000_000), film(0)));
        assertFalse(UtubotMenu.isOtherLength(cut(6_000_000), Video.from("abcdefghijk")));
    }

    @Test
    public void theActiveCutRowIsBoldWithACheckAndNoOnSuffix() {
        android.content.Context context = org.robolectric.RuntimeEnvironment.application;
        CharSequence title = UtubotMenu.playingTitle(context, "Highlights in 5 min · 5:44");

        org.junit.Assert.assertEquals("\u2713 Highlights in 5 min · 5:44", title.toString());
        android.text.style.StyleSpan[] spans = ((android.text.Spanned) title).getSpans(0, title.length(), android.text.style.StyleSpan.class);
        org.junit.Assert.assertEquals(1, spans.length);
        org.junit.Assert.assertEquals(android.graphics.Typeface.BOLD, spans[0].getStyle());
        assertFalse(context.getString(com.liskovsoft.smartyoutubetv2.common.R.string.utubot_cut_state_playing_now, "5:44 of 15:00").contains("(on)"));
        org.junit.Assert.assertEquals("Playing now · 5:44 of 15:00",
                context.getString(com.liskovsoft.smartyoutubetv2.common.R.string.utubot_cut_state_playing_now, "5:44 of 15:00"));
        org.junit.Assert.assertEquals("Cut: Highlights", context.getString(com.liskovsoft.smartyoutubetv2.common.R.string.utubot_cut_chip, "Highlights"));
    }

    @Test
    public void theAdjustedRowNamesTheOtherRelease() {
        android.content.Context context = org.robolectric.RuntimeEnvironment.application;
        UtubotModels.CutPreset preset = new UtubotModels.CutPreset();
        preset.adjustFromVideoId = "fabcdef0123";
        preset.adjustFromRelease = "The.Movie.1080p.WEB.mkv";

        org.junit.Assert.assertEquals("Use the cut from The.Movie.1080p.WEB.mkv (adjusted)", UtubotMenu.adjustTitle(context, preset));

        preset.adjustFromRelease = "A.Very.Long.Release.Name.That.Goes.On.And.On.Forever.2160p.mkv";
        org.junit.Assert.assertTrue(UtubotMenu.adjustTitle(context, preset).contains("\u2026"));
    }
}
