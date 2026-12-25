package com.liskovsoft.smartyoutubetv2.common.exoplayer.selector;

import com.google.android.exoplayer2.Format;
import com.google.android.exoplayer2.source.TrackGroup;
import com.google.android.exoplayer2.source.TrackGroupArray;
import com.google.android.exoplayer2.trackselection.DefaultTrackSelector;
import com.google.android.exoplayer2.util.MimeTypes;
import com.liskovsoft.smartyoutubetv2.common.exoplayer.selector.track.AudioTrack;
import com.liskovsoft.smartyoutubetv2.common.exoplayer.selector.track.MediaTrack;
import com.liskovsoft.smartyoutubetv2.common.exoplayer.selector.track.SubtitleTrack;
import com.liskovsoft.smartyoutubetv2.common.exoplayer.selector.track.VideoTrack;

import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

/**
 * The merged-source duplicate check of the track selector: it is meant for the adaptive renditions of a video and an audio stream,
 * and a text track of a file (SRT, ASS, WebVTT in Matroska or MP4) has no codecs and no bitrate, so the check would drop it.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class EmbeddedSubtitleDedupeTest {
    private static final Format SRT = text("2", MimeTypes.APPLICATION_SUBRIP, "eng");
    private static final Format ASS = text("3", MimeTypes.TEXT_VTT, "nld");
    private static final Format VIDEO = ExoFormatItem.from(FormatItem.TYPE_VIDEO, TrackSelectorManager.RENDERER_INDEX_VIDEO,
            "22", null, 1920, 1080, 30f, null, false, 0, false, false).getTrack().format;

    private TrackSelectorManager mManager;

    @Before
    public void setUp() {
        mManager = new TrackSelectorManager(RuntimeEnvironment.getApplication());
    }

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

    /** The list the picker reads: in a merged source the file's own text tracks are offered, next to the "none" option */
    @Test
    public void aMergedSourceOffersTheTracksOfTheFile() {
        assertEquals(3, subtitleTracks(true, SRT, ASS));
    }

    /** The same list from a single source: nothing is checked there, as before */
    @Test
    public void aSingleSourceOffersTheSameTracks() {
        assertEquals(3, subtitleTracks(false, SRT, ASS));
    }

    /** The check stays narrow: a video rendition without a codec is still dropped in a merged source */
    @Test
    public void aMergedSourceStillDropsAVideoTrackWithoutACodec() {
        assertEquals(1, videoTracks(true, VIDEO));
    }

    private int subtitleTracks(boolean mergedSource, Format... formats) {
        return offered(TrackSelectorManager.RENDERER_INDEX_SUBTITLE, mergedSource, formats);
    }

    private int videoTracks(boolean mergedSource, Format... formats) {
        return offered(TrackSelectorManager.RENDERER_INDEX_VIDEO, mergedSource, formats);
    }

    /** How many tracks the selector offers for one renderer: the saved pick, then the tracks of the source */
    private int offered(int rendererIndex, boolean mergedSource, Format... formats) {
        MediaTrack saved = MediaTrack.forRendererIndex(rendererIndex);
        saved.format = formats[0];

        mManager.setMergedSource(mergedSource);
        mManager.selectTrack(saved);

        TrackGroup[] groups = new TrackGroup[formats.length];

        for (int i = 0; i < formats.length; i++) {
            groups[i] = new TrackGroup(formats[i]);
        }

        if (rendererIndex == TrackSelectorManager.RENDERER_INDEX_SUBTITLE) {
            mManager.onSelectSubtitleTrack(new TrackGroupArray(groups), DefaultTrackSelector.Parameters.DEFAULT);
        } else {
            mManager.onSelectVideoTrack(new TrackGroupArray(groups), DefaultTrackSelector.Parameters.DEFAULT);
        }

        return rendererIndex == TrackSelectorManager.RENDERER_INDEX_SUBTITLE
                ? mManager.getSubtitleTracks().size()
                : mManager.getVideoTracks().size();
    }

    private static Format text(String id, String mimeType, String language) {
        return Format.createTextSampleFormat(id, mimeType, 0, language);
    }
}