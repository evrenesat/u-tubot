package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.app.Activity;

import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmFormat.Codec;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotRealDebridClient.Stream;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotStreamChoice.Limits;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotStreamChoice.Signature;

import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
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
public class UtubotStreamPrefsTest {
    private static final String SERIES = "tt0118480";
    private static final String ADDON = "torrentio";
    private static final long GB = 1024L * 1024 * 1024;
    private static final Limits TV_4K = UtubotStreamChoice.limitsFor(device());

    private UtubotSettings mSettings;

    @Before
    public void setUp() {
        Activity activity = Robolectric.buildActivity(Activity.class).setup().get();
        mSettings = UtubotSettings.instance(activity);
        mSettings.setFilmsStreamPrefs("{}");
    }

    private static Stream s(String label, int height, double gb) {
        return new Stream(label, "https://h/" + label.hashCode() + "/" + gb, height, (long) (gb * GB));
    }

    @Test
    public void aSignatureIsStoredPerSeriesAndForgotten() {
        Signature sig = Signature.of(s("[RD+] Stargate.SG-1.S01E22.1080p.WEB.x264-NTb", 1080, 2), ADDON);

        assertNull(UtubotStreamPrefs.get(mSettings, SERIES));
        UtubotStreamPrefs.put(mSettings, SERIES, sig);
        assertEquals(sig, UtubotStreamPrefs.get(mSettings, SERIES));
        assertFalse(UtubotStreamPrefs.get(mSettings, SERIES).manual);
        assertNull(UtubotStreamPrefs.get(mSettings, "tt0000001"));
        UtubotStreamPrefs.put(mSettings, SERIES, null);
        assertNull(UtubotStreamPrefs.get(mSettings, SERIES));
    }

    @Test
    public void aManualChoiceReplacesTheStoredSignature() {
        Signature first = Signature.of(s("[RD+] Stargate.SG-1.S01E21.1080p.WEB.x264-NTb", 1080, 2), ADDON);
        Signature manual = Signature.of(s("[RD+] Stargate.SG-1.S01E22.1080p.BluRay.x265.10bit-FGT", 1080, 3), ADDON, true);

        UtubotStreamPrefs.put(mSettings, SERIES, first);
        UtubotStreamPrefs.put(mSettings, SERIES, manual);

        assertEquals(manual, UtubotStreamPrefs.get(mSettings, SERIES));
    }

    @Test
    public void aStoredAutomaticSignatureIsIgnoredWhenA2160CachedDecodableStreamExists() {
        Stream old720 = s("[RD+] Show.S01E21.720p.WEB.x264-NTb", 720, 1);
        Stream uhd = s("[RD+] Show.S01E22.2160p.WEB.x265-AAA", 2160, 20);
        Stream hd = s("[RD+] Show.S01E22.1080p.WEB.x264-BBB", 1080, 8);
        Signature automatic720 = Signature.of(old720, ADDON);
        List<Stream> ranked = UtubotStreamChoice.ranked(Arrays.asList(old720, hd, uhd), TV_4K, UtubotStreamChoice.EPISODE_SECONDS_DEFAULT);

        assertNull(UtubotStreamPrefs.applicable(ranked, automatic720, TV_4K));
        assertSame(uhd, UtubotStreamPrefs.candidates(ranked, automatic720, ADDON, TV_4K).get(0));
        assertSame(uhd, UtubotStreamPrefs.preferred(ranked, automatic720, TV_4K));
    }

    @Test
    public void aManual720PickStillSticksWhenA2160StreamExists() {
        Stream manual720 = s("[RD+] Show.S01E21.720p.WEB.x264-NTb", 720, 1);
        Stream uhd = s("[RD+] Show.S01E22.2160p.WEB.x265-AAA", 2160, 20);
        Stream hd = s("[RD+] Show.S01E22.1080p.WEB.x264-BBB", 1080, 8);
        Signature manual = Signature.of(manual720, ADDON, true);
        List<Stream> ranked = UtubotStreamChoice.ranked(Arrays.asList(hd, uhd, manual720), TV_4K, UtubotStreamChoice.EPISODE_SECONDS_DEFAULT);

        assertSame(manual720, UtubotStreamPrefs.preferred(ranked, manual, TV_4K));
        assertSame(manual720, UtubotStreamPrefs.candidates(ranked, manual, ADDON, TV_4K).get(0));
    }

    @Test
    public void aSignatureWithTheManualFlagSurvivesTheJsonRoundTrip() {
        Signature manual = Signature.of(s("[RD+] Show.S01E22.720p.WEB.x264-NTb", 720, 1), ADDON, true);

        assertTrue(Signature.fromJson(manual.toJson()).manual);
        assertFalse(Signature.fromJson(Signature.of(s("[RD+] Show.S01E22.720p.WEB.x264-NTb", 720, 1), ADDON).toJson()).manual);
    }

    @Test
    public void theSeriesIdIsTheImdbPartOfTheSourceKey() {
        assertEquals(SERIES, UtubotStreamPrefs.seriesOf("imdb:tt0118480:S1E22"));
        assertEquals(SERIES, UtubotStreamPrefs.seriesOf("tt0118480"));
        assertEquals("", UtubotStreamPrefs.seriesOf(null));
    }

    @Test
    public void theStoredSignatureFromEpisodeTwentyOneWinsForTwentyTwo() {
        Stream e21 = s("[RD+] Stargate.SG-1.S01E21.1080p.WEB.x264-NTb", 1080, 2);
        UtubotStreamPrefs.put(mSettings, SERIES, Signature.of(e21, ADDON));

        Stream e22Playable = s("[RD+] Stargate.SG-1.S01E22.1080p.WEB.x264-AAA", 1080, 1);
        Stream e22Same = s("[RD+] Stargate.SG-1.S01E22.1080p.WEB.x264-NTb", 1080, 2.5);
        List<Stream> ranked = UtubotStreamChoice.ranked(Arrays.asList(e22Playable, e22Same), TV_4K, UtubotStreamChoice.EPISODE_SECONDS_DEFAULT);

        List<Stream> order = UtubotStreamPrefs.candidates(ranked, UtubotStreamPrefs.get(mSettings, SERIES), ADDON, TV_4K);

        assertSame(e22Same, order.get(0));
        assertEquals(2, order.size());
    }

    @Test
    public void withoutAStoredSignatureThePlayableOrderStands() {
        Stream a = s("[RD+] Show.S01E22.1080p.WEB.x264-A", 1080, 2);
        Stream b = s("[RD+] Show.S01E22.720p.WEB.x264-B", 720, 1);
        List<Stream> ranked = Arrays.asList(a, b);

        assertEquals(ranked, UtubotStreamPrefs.candidates(ranked, null, ADDON, TV_4K));
    }

    @Test
    public void aStickyStreamThatFailsFallsBackToTheNextCandidateOnce() {
        Stream sticky = s("[RD+] Show.S01E22.1080p.WEB.x264-NTb", 1080, 2);
        Stream next = s("[RD+] Show.S01E22.1080p.WEB.x264-OTHER", 1080, 2);
        Stream uncachedLast = new Stream("[RD download] Show.S01E22.2160p", "https://h/u", 2160, 9 * GB, true);

        List<Stream> order = Arrays.asList(sticky, next, uncachedLast);

        assertSame(next, UtubotStreamPrefs.fallback(order, sticky));
        assertNull(UtubotStreamPrefs.fallback(Arrays.asList(sticky, uncachedLast), sticky));
        assertNull(UtubotStreamPrefs.fallback(Arrays.asList(sticky), sticky));
    }

    @Test
    public void theDetailsPathPlaysTheRememberedStreamWhenItIsAvailable() {
        Stream first = s("[RD+] Show.S01E22.1080p.WEB.x264-AAA", 1080, 2);
        Stream remembered = s("[RD+] Show.S01E22.1080p.WEB.x264-NTb", 1080, 2);
        List<Stream> ranked = Arrays.asList(first, remembered);
        Signature stored = Signature.of(remembered, ADDON);

        assertSame(remembered, UtubotStreamPrefs.remembered(ranked, stored, TV_4K));
        assertSame(remembered, UtubotStreamPrefs.preferred(ranked, stored, TV_4K));
    }

    @Test
    public void theDetailsPathPlaysTheRankedFirstWhenTheRememberedStreamIsMissing() {
        Stream first = s("[RD+] Show.S01E22.1080p.WEB.x264-AAA", 1080, 2);
        Stream uncachedSame = new Stream("[RD download] Show.S01E22.2160p.WEB.x265-NTb", "https://h/d", 2160, 9 * GB, true);
        Signature stored = Signature.of(s("[RD+] Show.S01E22.2160p.WEB.x265-NTb", 2160, 9), ADDON);
        List<Stream> ranked = Arrays.asList(first, uncachedSame);

        assertNull(UtubotStreamPrefs.remembered(ranked, stored, TV_4K));
        assertSame(first, UtubotStreamPrefs.preferred(ranked, stored, TV_4K));
    }

    @Test
    public void theDetailsPathPlaysTheRankedFirstWithoutAStoredSignature() {
        Stream first = s("[RD+] Show.S01E22.1080p.WEB.x264-AAA", 1080, 2);
        Stream second = s("[RD+] Show.S01E22.720p.WEB.x264-BBB", 720, 1);
        List<Stream> ranked = Arrays.asList(first, second);

        assertNull(UtubotStreamPrefs.remembered(ranked, null, TV_4K));
        assertSame(first, UtubotStreamPrefs.preferred(ranked, null, TV_4K));
        assertNull(UtubotStreamPrefs.preferred(Arrays.<Stream>asList(), null, TV_4K));
    }

    @Test
    public void aStreamIsKeptOnlyAfterSixtySecondsWithoutAnError() {
        assertFalse(UtubotStreamPrefs.keepAfterPlay(59, false));
        assertTrue(UtubotStreamPrefs.keepAfterPlay(60, false));
        assertFalse(UtubotStreamPrefs.keepAfterPlay(3600, true));
    }

    @Test
    public void theDefaultsAreTheContractsNumbers() {
        assertEquals(60, UtubotStreamChoice.STICKY_AFTER_S);
        assertEquals(15, UtubotStreamChoice.START_TIMEOUT_S);
        assertEquals(Codec.H264, UtubotStreamChoice.limitsFor(device(Codec.H264)).decoded[0]);
    }

    private static UtubotFilmFormat.Device device(Codec... codecs) {
        List<Codec> list = Arrays.asList(codecs.length == 0 ? new Codec[] {Codec.H264, Codec.HEVC} : codecs);

        return new UtubotFilmFormat.Device() {
            @Override
            public boolean decodes(Codec codec) {
                return list.contains(codec);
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
    }
}
