package com.liskovsoft.smartyoutubetv2.common.exoplayer.selector;

import com.google.android.exoplayer2.Format;
import com.google.android.exoplayer2.util.MimeTypes;
import com.liskovsoft.smartyoutubetv2.common.exoplayer.selector.track.AudioTrack;
import com.liskovsoft.smartyoutubetv2.common.exoplayer.selector.track.SubtitleTrack;
import com.liskovsoft.smartyoutubetv2.common.exoplayer.selector.track.VideoTrack;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;

import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class EmbeddedSubtitleDedupeTest {
    @Test
    public void embeddedSubtitleIsKeptInMergedSource() {
        SubtitleTrack track = new SubtitleTrack(TrackSelectorManager.RENDERER_INDEX_SUBTITLE);
        track.format = Format.createTextSampleFormat("2", MimeTypes.APPLICATION_SUBRIP, 0, "eng");

        assertFalse(TrackSelectorManager.needsUniqueCheck(true, track));
    }

    @Test
    public void mergedSourceStillChecksAdaptiveTracks() {
        VideoTrack video = new VideoTrack(TrackSelectorManager.RENDERER_INDEX_VIDEO);
        AudioTrack audio = new AudioTrack(TrackSelectorManager.RENDERER_INDEX_AUDIO);

        assertTrue(TrackSelectorManager.needsUniqueCheck(true, video));
        assertTrue(TrackSelectorManager.needsUniqueCheck(true, audio));
    }

    @Test
    public void singleSourceNeverChecks() {
        AudioTrack audio = new AudioTrack(TrackSelectorManager.RENDERER_INDEX_AUDIO);

        assertFalse(TrackSelectorManager.needsUniqueCheck(false, audio));
    }
}
