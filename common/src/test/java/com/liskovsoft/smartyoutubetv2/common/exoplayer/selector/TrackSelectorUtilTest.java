package com.liskovsoft.smartyoutubetv2.common.exoplayer.selector;

import com.google.android.exoplayer2.Format;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;

import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class TrackSelectorUtilTest {
    private static Format video(String codecs, int bitrate, int width, int height) {
        return Format.createVideoSampleFormat("313", "video/hevc", codecs, bitrate, Format.NO_VALUE, width, height, 30f, null, null);
    }

    @Test
    public void theLogLineCarriesTheChosenBitrateForA4KStream() {
        String line = TrackSelectorUtil.playbackLine(video("h265", 80_000_000, 3840, 2160));

        assertTrue(line, line.contains("video/hevc"));
        assertTrue(line, line.contains("h265"));
        assertTrue(line, line.contains("3840x2160"));
        assertTrue(line, line.contains("Mbps"));
    }

    @Test
    public void theLogLineOmitTheBitrateWhenTheFormatHasNone() {
        String line = TrackSelectorUtil.playbackLine(video("h265", Format.NO_VALUE, 1920, 1080));

        assertTrue(line, line.contains("1920x1080"));
        assertFalse(line, line.contains("Mbps"));
    }
}
