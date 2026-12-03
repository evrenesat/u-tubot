package com.liskovsoft.smartyoutubetv2.common.utubot;

import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmFormat.Codec;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotRealDebridClient.Stream;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotStreamChoice.Limits;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotStreamChoice.Signature;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;

import java.util.Arrays;
import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertSame;
import static org.junit.Assert.assertTrue;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotStreamChoiceTest {
    private static final long GB = 1024L * 1024 * 1024;
    private static final long EPISODE_S = 45 * 60;
    private static final String ADDON = "torrentio";
    private static final Limits TV = new Limits(UtubotStreamChoice.MAX_HEIGHT_DEFAULT, UtubotStreamChoice.ASSUMED_BITS_PER_S,
            Codec.H264, Codec.HEVC);
    private static final Limits NO_HEVC = new Limits(UtubotStreamChoice.MAX_HEIGHT_DEFAULT, UtubotStreamChoice.ASSUMED_BITS_PER_S, Codec.H264);

    /** The three releases the owner tried for Stargate SG-1 S01E22, long names shortened, their tags kept */
    private static final String AI_X264 = "[RD+] Stargate.SG-1.S01E22.1080p.AI.Upscale.WEB.x264-NTb";
    private static final String BLURAY_PACK = "[RD+] Stargate.SG-1.S01-S10.Complete.BluRay.1080p.x265.10bit-FGT";
    private static final String SEASON_AI = "[RD+] Stargate SG-1 Season 1 S01 1080p AI Upscale.mkv";

    private static Stream s(String label, int height, double gb) {
        return new Stream(label, "https://h/" + label.hashCode() + "/" + gb, height, (long) (gb * GB));
    }

    private static Stream uncached(String label, int height, double gb) {
        return new Stream("[RD download] " + label, "https://h/u/" + label.hashCode(), height, (long) (gb * GB), true);
    }

    @Test
    public void aRemuxLosesToACachedOneOneNineSeventyEightHundredP() {
        Stream remux4k = s("[RD+] Movie.2160p.BluRay.REMUX.HEVC.10bit-GROUP", 2160, 60);
        Stream hd = s("[RD+] Movie.1080p.WEB.x264-NTb", 1080, 4);

        List<Stream> ranked = UtubotStreamChoice.ranked(Arrays.asList(remux4k, hd), TV, EPISODE_S);

        assertSame(hd, ranked.get(0));
        assertEquals(Arrays.asList(hd, remux4k), ranked);
    }

    @Test
    public void aStreamAboveTheMaxHeightIsNotPlayableFirst() {
        Stream fourK = s("[RD+] Movie.2160p.WEB.x264-GRP", 2160, 6);
        Stream hd = s("[RD+] Movie.1080p.WEB.x264-GRP", 1080, 6);

        assertEquals(Arrays.asList(hd, fourK), UtubotStreamChoice.ranked(Arrays.asList(fourK, hd), TV, EPISODE_S));
    }

    @Test
    public void anUncachedStreamLosesToACachedOneEvenWhenBigger() {
        Stream cached = s("[RD+] Show.S01E22.720p.WEB.x264-NTb", 720, 1);
        Stream uncachedBig = uncached("Show.S01E22.1080p.BluRay.x264-GRP", 1080, 9);

        assertEquals(Arrays.asList(cached, uncachedBig), UtubotStreamChoice.ranked(Arrays.asList(uncachedBig, cached), TV, EPISODE_S));
    }

    @Test
    public void hevcTenBitIsLastWhenTheTvHasNoHevcDecoderAndTheSmallerWinsWhenItHasOne() {
        Stream hevc = s("[RD+] Show.S01E22.1080p.BluRay.x265.10bit-FGT", 1080, 2);
        Stream h264 = s("[RD+] Show.S01E22.1080p.WEB.x264-NTb", 1080, 3);

        assertEquals(Arrays.asList(h264, hevc), UtubotStreamChoice.ranked(Arrays.asList(hevc, h264), NO_HEVC, EPISODE_S));
        assertEquals(Arrays.asList(hevc, h264), UtubotStreamChoice.ranked(Arrays.asList(h264, hevc), TV, EPISODE_S));
    }

    @Test
    public void aBitrateAboveTheLinkShareIsNotPlayableFirst() {
        Limits slow = new Limits(1080, 5_000_000L, Codec.H264);
        Stream huge = s("[RD+] Show.S01E22.1080p.WEB.x264-A", 1080, 8);
        Stream small = s("[RD+] Show.S01E22.1080p.WEB.x264-B", 1080, 1);

        assertFalse(UtubotStreamChoice.fitsBitrate(huge, slow, EPISODE_S));
        assertTrue(UtubotStreamChoice.fitsBitrate(small, slow, EPISODE_S));
        assertEquals(Arrays.asList(small, huge), UtubotStreamChoice.ranked(Arrays.asList(huge, small), slow, EPISODE_S));
    }

    @Test
    public void sizeIsTheLastTieBreakerSmallestFirst() {
        Stream big = s("[RD+] Show.S01E22.1080p.WEB.x264-AAA", 1080, 4);
        Stream small = s("[RD+] Show.S01E22.1080p.WEB.x264-BBB", 1080, 2);

        assertEquals(Arrays.asList(small, big), UtubotStreamChoice.ranked(Arrays.asList(big, small), TV, EPISODE_S));
    }

    @Test
    public void theThreeOwnerReleasesHaveTheSignaturesTheirTagsSay() {
        Signature ai = Signature.of(s(AI_X264, 1080, 2), ADDON);
        Signature pack = Signature.of(s(BLURAY_PACK, 1080, 30), ADDON);
        Signature season = Signature.of(s(SEASON_AI, 1080, 8), ADDON);

        assertEquals("RD+", ai.provider);
        assertEquals("NTb", ai.group);
        assertEquals("H.264", ai.codec);
        assertFalse(ai.pack);
        assertEquals("FGT", pack.group);
        assertTrue(pack.pack);
        assertTrue(season.pack);
        assertEquals(season.toJson().toString(), Signature.of(s(SEASON_AI, 1080, 8), ADDON).toJson().toString());
    }

    @Test
    public void thePatternMasksTheEpisodeSoE21AndE22ShareIt() {
        Signature e21 = Signature.of(s("[RD+] Stargate.SG-1.S01E21.1080p.WEB.x264-NTb", 1080, 2), ADDON);
        Signature e22 = Signature.of(s("[RD+] Stargate.SG-1.S01E22.1080p.WEB.x264-NTb", 1080, 2), ADDON);

        assertEquals(e21.pattern, e22.pattern);
        assertTrue(e22.pattern.contains("S##E##"));
    }

    @Test
    public void theSignatureRoundTripsThroughJson() throws Exception {
        Signature ai = Signature.of(s(AI_X264, 1080, 2), ADDON);

        assertEquals(ai, Signature.fromJson(new org.json.JSONObject(ai.toJson().toString())));
        assertNull(Signature.fromJson(null));
    }

    @Test
    public void episodeTwentyOneSignatureMatchesEpisodeTwentyTwoAcrossTheList() {
        Stream e21 = s("[RD+] Stargate.SG-1.S01E21.1080p.WEB.x264-NTb", 1080, 2);
        Signature wanted = Signature.of(e21, ADDON);
        Stream e22Same = s("[RD+] Stargate.SG-1.S01E22.1080p.WEB.x264-NTb", 1080, 2.5);
        Stream e22Other = s("[RD+] Stargate.SG-1.S01E22.1080p.BluRay.x265-FGT", 1080, 3);

        assertSame(e22Same, UtubotStreamChoice.matchSignature(Arrays.asList(e22Other, e22Same), wanted, ADDON));
    }

    @Test
    public void withoutAnExactGroupTheResolutionCodecAndProviderMatch() {
        Signature wanted = new Signature(ADDON, "RD+", 1080, "H.264", "", "", false);
        Stream other = s("[RD+] Show.S01E22.1080p.WEB.x264-OTHER", 1080, 2);

        assertSame(other, UtubotStreamChoice.matchSignature(Arrays.asList(other), wanted, ADDON));
    }

    @Test
    public void aPackNeverMatchesAnEpisodeAndAnUncachedStreamNeverMatches() {
        Signature episode = Signature.of(s("[RD+] Show.S01E21.1080p.WEB.x264-NTb", 1080, 2), ADDON);
        Stream pack = s("[RD+] Show.S01-S10.Complete.BluRay.1080p.x265.10bit-FGT", 1080, 30);

        assertNull(UtubotStreamChoice.matchSignature(Arrays.asList(pack), episode, ADDON));
        Signature cachedWanted = Signature.of(s("[RD+] Show.S01E22.1080p.WEB.x264-NTb", 1080, 2), ADDON);
        assertNull(UtubotStreamChoice.matchSignature(Arrays.asList(uncached("Show.S01E22.1080p.WEB.x264-NTb", 1080, 2)), cachedWanted, ADDON));
    }

    @Test
    public void theScoreStartsWithCachedThenHeightThenCodecThenBitrate() {
        Stream cachedGood = s("[RD+] Show.S01E22.1080p.WEB.x264-A", 1080, 2);
        List<Integer> score = UtubotStreamChoice.playableScore(cachedGood, TV, EPISODE_S);

        assertEquals(Arrays.asList(1, 1, 1, 1), score);
        assertEquals(Arrays.asList(0, 1, 1, 1), UtubotStreamChoice.playableScore(uncached("Show.1080p.x264", 1080, 2), TV, EPISODE_S));
    }
}
