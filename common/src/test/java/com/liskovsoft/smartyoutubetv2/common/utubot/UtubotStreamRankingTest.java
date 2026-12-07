package com.liskovsoft.smartyoutubetv2.common.utubot;

import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmFormat.Codec;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotRealDebridClient.Stream;

import org.junit.Test;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertSame;
import static org.junit.Assert.assertTrue;

/**
 * The one ranking of a film's streams (#377), built from the owner's list of Eternal Sunshine, and the short list of the Cuts question.
 */
public class UtubotStreamRankingTest {
    private static final long GB = 1024L * 1024 * 1024;
    private static final long EPISODE_S = UtubotStreamChoice.EPISODE_SECONDS_DEFAULT;
    private static final long FILM_S = UtubotStreamChoice.FILM_SECONDS_DEFAULT;

    private static UtubotFilmFormat.Device tv(boolean dv, boolean hdr) {
        return new UtubotFilmFormat.Device() {
            @Override
            public boolean decodes(Codec codec) {
                return true;
            }

            @Override
            public int maxHeight() {
                return 2160;
            }

            @Override
            public boolean decodesDolbyVision() {
                return dv;
            }

            @Override
            public boolean displaysHdr10() {
                return hdr;
            }
        };
    }

    private static Stream s(String name, int height, double gb) {
        return new Stream(name, "https://h/" + name.hashCode() + "/" + gb, height, (long) (gb * GB));
    }

    private final Stream dvRemux = s("2160p HEVC 10-bit DV HDR10 Remux", 2160, 74.2);
    private final Stream dvRemuxDts = s("2160p HEVC 10-bit DV DTS-HD Remux", 2160, 70.7);
    private final Stream aac = s("2160p HEVC 10-bit HDR10 AAC 5.1 Blu-ray", 2160, 10.8);
    private final Stream dvBluray = s("2160p HEVC 10-bit DV HDR10 DTS-HD 5.1 Blu-ray", 2160, 24.0);
    private final Stream bluray = s("2160p HEVC 10-bit HDR10 DTS-HD 5.1 Blu-ray", 2160, 23.2);
    private final Stream dvUnknown = s("2160p HEVC 10-bit Dolby Vision Blu-ray", 2160, 20.0);
    private final Stream dv5 = s("2160p HEVC DV P5 WEB-DL", 2160, 15.0);
    private final Stream hd = s("1080p x264 Blu-ray", 1080, 8.0);
    private final Stream bigHd = s("1080p x264 Blu-ray", 1080, 40.0);

    private List<Stream> rank(UtubotFilmFormat.Device device, Stream... streams) {
        return UtubotRealDebridClient.sortedFor(Arrays.asList(streams), device, EPISODE_S);
    }

    @Test
    public void aRemuxIsNotTheDefaultWhileAFourKFileThatFitsTheLinkExists() {
        List<Stream> ranked = rank(tv(false, true), dvRemux, dvRemuxDts, aac, dvBluray, bluray, hd);

        assertSame(dvBluray, ranked.get(0));
        assertTrue(ranked.indexOf(dvRemux) > ranked.indexOf(hd));
        assertTrue(ranked.indexOf(dvRemux) > ranked.indexOf(aac));
        assertTrue(ranked.contains(dvRemux) && ranked.contains(dvRemuxDts)); // still on offer
    }

    @Test
    public void withinAResolutionTheLargerFileIsTheTieBreakerAmongTheAllowed() {
        Stream bigHd1080 = s("1080p x264 Blu-ray", 1080, 40.0);
        List<Stream> ranked = rank(tv(false, true), hd, bigHd1080);

        assertEquals(Arrays.asList(bigHd1080, hd), ranked);
    }

    @Test
    public void aStreamTheTvCannotShowInColourIsLast() {
        List<Stream> ranked = rank(tv(false, true), dv5, dvRemux, hd);

        assertEquals(Arrays.asList(hd, dvRemux, dv5), ranked);
    }

    @Test
    public void fourKStreamsOfOneHeightTieOnTheScoreAndTheLargerFileWins() {
        List<Stream> ranked = rank(tv(false, true), dvUnknown, dvBluray, aac);

        assertEquals(Arrays.asList(dvBluray, dvUnknown, aac), ranked);
    }

    @Test
    public void onANonHdrTvTheHdrFileRanksByResolutionAndSizeLikeAnySdr() {
        assertEquals(Arrays.asList(bluray, hd), rank(tv(false, false), bluray, hd));
    }

    @Test
    public void aFourKRemuxOfAFilmThatFitsTheLinkRanksFirstOnA4kTv() {
        Stream remux = s("2160p HEVC 10-bit HDR10 Remux", 2160, 58);
        Stream fourK = s("2160p HEVC 10-bit HDR10 WEB-DL", 2160, 22);
        Stream hd1080 = s("1080p x264 Blu-ray", 1080, 11);
        Stream hd720 = s("720p x264 WEB-DL", 720, 2);

        List<Stream> ranked = UtubotRealDebridClient.sortedFor(Arrays.asList(hd720, hd1080, fourK, remux), tv(false, true), 126 * 60L);

        assertEquals(Arrays.asList(remux, fourK, hd1080, hd720), ranked);
    }

    @Test
    public void aFilmRunningTimeDecidesTheBitrateCheck() {
        long film = 126 * 60L;
        long episode = 45 * 60L;
        Stream remux = s("2160p HEVC 10-bit HDR10 Remux", 2160, 58);
        Stream fourK = s("2160p HEVC 10-bit HDR10 WEB-DL", 2160, 22);

        assertEquals(Arrays.asList(remux, fourK), UtubotRealDebridClient.sortedFor(Arrays.asList(fourK, remux), tv(false, true), film));
        assertTrue(UtubotStreamChoice.fitsBitrate(remux, UtubotStreamChoice.limitsFor(tv(false, true)), film));
        assertFalse(UtubotStreamChoice.fitsBitrate(remux, UtubotStreamChoice.limitsFor(tv(false, true)), episode));
        assertEquals(Arrays.asList(fourK, remux), UtubotRealDebridClient.sortedFor(Arrays.asList(remux, fourK), tv(false, true), episode));
    }

    @Test
    public void theUnknownRunningTimeIsTwoHoursForAFilmAndFortyFiveMinutesForAnEpisode() {
        assertEquals(2 * 60 * 60L, UtubotStreamChoice.runningSecondsFor(0, false));
        assertEquals(45 * 60L, UtubotStreamChoice.runningSecondsFor(0, true));
        assertEquals(126 * 60L, UtubotStreamChoice.runningSecondsFor(126 * 60_000L, false));
        assertEquals(45 * 60L, UtubotStreamChoice.runningSecondsFor(45 * 60_000L, true));
    }

    @Test
    public void identicalLookingStreamsAreOneRowAndPlaysStreamIsFirst() {
        Stream twin = s("2160p HEVC 10-bit HDR10 AAC 5.1 Blu-ray", 2160, 10.8);
        List<Stream> ranked = rank(tv(false, true), bluray, aac, twin, hd);

        List<UtubotFilmStreamPick.Group> groups = UtubotFilmStreamPick.groups(ranked, hd);

        assertEquals(3, groups.size());
        assertSame(hd, groups.get(0).stream);
        assertEquals(2, groups.stream().filter(g -> g.count == 2).findFirst().get().count);
        assertTrue(groups.get(0).label(true).endsWith("(Play uses this)"));
        assertTrue(groups.get(1).label(false).contains("GB"));
    }

    @Test
    public void theShortListHasFiveRowsAndTwentyStreamsAreStillAllReachable() {
        List<Stream> many = new ArrayList<>();

        for (int i = 0; i < 24; i++) {
            many.add(s("2160p HEVC 10-bit HDR10 Blu-ray " + i, 2160, 5 + i * 0.5));
        }

        List<Stream> ranked = UtubotRealDebridClient.sortedFor(many, tv(false, true), EPISODE_S);
        List<UtubotFilmStreamPick.Group> all = UtubotFilmStreamPick.groups(ranked, UtubotFilmStreamPick.best(ranked));

        assertEquals(24, all.size());
        assertEquals(5, UtubotFilmStreamPick.shortList(all).size());
        assertSame(UtubotFilmStreamPick.best(ranked), all.get(0).stream);
        assertEquals(all.subList(0, 3), UtubotFilmStreamPick.shortList(all).subList(0, 3));
        assertEquals(Collections.emptyList(), UtubotFilmStreamPick.shortList(Collections.emptyList()));
    }
}
