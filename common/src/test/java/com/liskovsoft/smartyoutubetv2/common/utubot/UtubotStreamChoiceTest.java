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
    private static final Limits TV = new Limits(2160, UtubotStreamChoice.ASSUMED_BITS_PER_S, Codec.H264, Codec.HEVC);
    private static final Limits TV_1080 = new Limits(1080, UtubotStreamChoice.ASSUMED_BITS_PER_S, Codec.H264, Codec.HEVC);
    private static final Limits NO_HEVC = new Limits(2160, UtubotStreamChoice.ASSUMED_BITS_PER_S, Codec.H264);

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
    public void owner_4kTvFastLink_prefers2160Cached() {
        Stream uhd = s("[RD+] Movie.2160p.WEB.x265.HEVC-GRP", 2160, 20);
        Stream fhd = s("[RD+] Movie.1080p.WEB.x264-NTb", 1080, 8);
        Stream hd = s("[RD+] Movie.720p.WEB.x264-NTb", 720, 2);

        assertSame(uhd, UtubotStreamChoice.ranked(Arrays.asList(hd, fhd, uhd), TV, EPISODE_S).get(0));
    }

    @Test
    public void aOneEightyDisplayPlaysOneEightyNotTheFourK() {
        Stream uhd = s("[RD+] Movie.2160p.WEB.x265.HEVC-GRP", 2160, 20);
        Stream fhd = s("[RD+] Movie.1080p.WEB.x264-NTb", 1080, 8);

        assertEquals(Arrays.asList(fhd, uhd), UtubotStreamChoice.ranked(Arrays.asList(uhd, fhd), TV_1080, EPISODE_S));
    }

    @Test
    public void limitsTakeTheHeightFromTheDisplay() {
        UtubotFilmFormat.Device fourK = new UtubotFilmFormat.Device() {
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
                return false;
            }

            @Override
            public boolean displaysHdr10() {
                return true;
            }
        };

        assertEquals(2160, UtubotStreamChoice.limitsFor(fourK).maxHeight);
        assertEquals(200_000_000L, UtubotStreamChoice.limitsFor(fourK).bitsPerS);
    }

    @Test
    public void aStreamAboveTheDisplayHeightIsNotPlayableFirst() {
        Stream fourK = s("[RD+] Movie.2160p.WEB.x264-GRP", 2160, 6);
        Stream hd = s("[RD+] Movie.1080p.WEB.x264-GRP", 1080, 6);

        assertEquals(Arrays.asList(hd, fourK), UtubotStreamChoice.ranked(Arrays.asList(fourK, hd), TV_1080, EPISODE_S));
    }

    @Test
    public void aCachedFourKStreamTooBigForTheLinkLosesToACachedOneEightyP() {
        Stream remux4k = s("[RD+] Movie.2160p.BluRay.REMUX.HEVC.10bit-GROUP", 2160, 60);
        Stream hd = s("[RD+] Movie.1080p.WEB.x264-NTb", 1080, 4);

        assertEquals(Arrays.asList(hd, remux4k), UtubotStreamChoice.ranked(Arrays.asList(remux4k, hd), TV, EPISODE_S));
    }

    @Test
    public void anUncachedFourKStreamLosesToACachedOneEightyPEvenWhenBigger() {
        Stream cached = s("[RD+] Show.S01E22.1080p.WEB.x264-NTb", 1080, 1);
        Stream uncachedBig = uncached("Show.S01E22.2160p.BluRay.x265-GRP", 2160, 20);

        assertEquals(Arrays.asList(cached, uncachedBig), UtubotStreamChoice.ranked(Arrays.asList(uncachedBig, cached), TV, EPISODE_S));
    }

    @Test
    public void undecodableCodecLosesToADecodableOneOfAnyResolution() {
        Stream hevc4k = s("[RD+] Show.S01E22.2160p.WEB.x265.10bit-FGT", 2160, 8);
        Stream h264 = s("[RD+] Show.S01E22.1080p.WEB.x264-NTb", 1080, 3);

        assertEquals(Arrays.asList(h264, hevc4k), UtubotStreamChoice.ranked(Arrays.asList(hevc4k, h264), NO_HEVC, EPISODE_S));
        assertEquals(Arrays.asList(hevc4k, h264), UtubotStreamChoice.ranked(Arrays.asList(h264, hevc4k), TV, EPISODE_S));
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
    public void aStreamAtOnePointFiveTimesItsBitrateAboveTheLinkIsNotPlayableFirst() {
        Limits link30 = new Limits(2160, 30_000_000L, Codec.H264, Codec.HEVC);
        long film = 2 * 60 * 60;
        Stream at22 = new Stream("[RD+] Film.2160p.HEVC.WEB-DL-A", "https://h/a", 2160, (long) (22_000_000L * film / 8));
        Stream at15 = new Stream("[RD+] Film.2160p.HEVC.WEB-DL-B", "https://h/b", 2160, (long) (15_000_000L * film / 8));

        assertFalse(UtubotStreamChoice.fitsBitrate(at22, link30, film));
        assertTrue(UtubotStreamChoice.fitsBitrate(at15, link30, film));
        assertEquals(Arrays.asList(at15, at22), UtubotStreamChoice.ranked(Arrays.asList(at22, at15), link30, film));
    }

    @Test
    public void withinAResolutionTheLargerFileWins() {
        Stream big = s("[RD+] Show.S01E22.1080p.WEB.x264-AAA", 1080, 4);
        Stream small = s("[RD+] Show.S01E22.1080p.WEB.x264-BBB", 1080, 2);

        assertEquals(Arrays.asList(big, small), UtubotStreamChoice.ranked(Arrays.asList(small, big), TV, EPISODE_S));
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
        Signature wanted = new Signature(ADDON, "RD+", 1080, "H.264", "", "", false, false);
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
    public void theScoreStartsWithCachedThenCodecThenHeightThenBitrateThenResolution() {
        Stream cachedGood = s("[RD+] Show.S01E22.1080p.WEB.x264-A", 1080, 2);
        List<Integer> score = UtubotStreamChoice.playableScore(cachedGood, TV, EPISODE_S);

        assertEquals(Arrays.asList(1, 1, 1, 1, 1080), score);
        assertEquals(Arrays.asList(0, 1, 1, 1, 1080), UtubotStreamChoice.playableScore(uncached("Show.1080p.x264", 1080, 2), TV, EPISODE_S));
    }

    @Test
    public void owner_4kTvOn2GHzWifi_prefers1080() {
        Stream uhd = s("[RD+] Movie.2160p.WEB.x265-GRP", 2160, 20);
        Stream fhd = s("[RD+] Movie.1080p.BluRay.x264-NTb", 1080, 5);
        UtubotFilmFormat.Device tv = fourKDevice(30_000_000L);
        Limits limits = UtubotStreamChoice.limitsFor(tv);

        assertEquals(30_000_000L, limits.bitsPerS);
        assertEquals(Arrays.asList(fhd, uhd), UtubotStreamChoice.ranked(Arrays.asList(uhd, fhd), limits, EPISODE_S));
    }

    @Test
    public void aMeasurementOnlyLowersTheLinkAfterARealStall() {
        assertEquals(100_800_000L, UtubotLinkEstimate.effective(12_000_000L, 144, 200_000_000L, false));
        assertEquals(12_000_000L, UtubotLinkEstimate.effective(12_000_000L, 144, 200_000_000L, true));
        assertEquals(100_800_000L, UtubotLinkEstimate.effective(0, 144, 200_000_000L, false));
        assertEquals(120_000_000L, UtubotLinkEstimate.effective(120_000_000L, 144, 200_000_000L, false));
        assertEquals(100_800_000L, UtubotLinkEstimate.effective(120_000_000L, 144, 200_000_000L, true));
        assertEquals(200_000_000L, UtubotLinkEstimate.effective(50_000_000L, 0, 200_000_000L, false));
        assertEquals(50_000_000L, UtubotLinkEstimate.effective(50_000_000L, 0, 200_000_000L, true));
        assertEquals(300_000_000L, UtubotLinkEstimate.effective(300_000_000L, 0, 200_000_000L, false));
        assertEquals(200_000_000L, UtubotLinkEstimate.effective(0, 0, 200_000_000L, false));
    }

    private static UtubotFilmFormat.Device fourKDevice(long linkBitsPerS) {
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
                return false;
            }

            @Override
            public boolean displaysHdr10() {
                return true;
            }

            @Override
            public long linkBitsPerS() {
                return linkBitsPerS;
            }
        };
    }
}
