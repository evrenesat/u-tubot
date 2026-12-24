package com.liskovsoft.smartyoutubetv2.common.exoplayer.selector;

import com.google.android.exoplayer2.Format;
import com.google.android.exoplayer2.source.TrackGroup;
import com.google.android.exoplayer2.source.TrackGroupArray;
import com.google.android.exoplayer2.util.MimeTypes;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;

import java.util.Collections;
import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class SubtitleTrackLogTest {
    private static Format srt() {
        return Format.createTextSampleFormat("2", MimeTypes.APPLICATION_SUBRIP, 0, "eng");
    }

    private static Format pgs() {
        return Format.createImageSampleFormat("4", MimeTypes.APPLICATION_PGS, null, Format.NO_VALUE, 0, null, "tur", null);
    }

    private static Format video() {
        return Format.createVideoSampleFormat("0", MimeTypes.VIDEO_H264, null, Format.NO_VALUE, Format.NO_VALUE, 1920, 1080, 25, null, null);
    }

    private static TrackGroupArray groups(Format... formats) {
        TrackGroup[] array = new TrackGroup[formats.length];

        for (int i = 0; i < formats.length; i++) {
            array[i] = new TrackGroup(formats[i]);
        }

        return new TrackGroupArray(array);
    }

    @Test
    public void textTracksAreListedWithTheirMimeAndSupport() {
        TrackGroupArray groups = groups(video(), srt(), pgs());
        List<String> lines = SubtitleTrackLog.describeAll(groups, Collections.emptySet());

        assertEquals(2, lines.size());
        assertTrue(lines.get(0), lines.get(0).contains("g=1 t=0") && lines.get(0).contains("lang=en") && lines.get(0).contains("mime=application/x-subrip"));
        assertTrue(lines.get(0).contains("supported=yes") && lines.get(0).contains("selected=no"));
        assertTrue(lines.get(1), lines.get(1).contains("g=2 t=0") && lines.get(1).contains("mime=application/pgs"));
    }

    @Test
    public void pgsIsListedAsImageAndTheTextDecodersDrawIt() {
        assertTrue(SubtitleTrackLog.supported(pgs()));
    }

    @Test
    public void selectedTrackIsMarked() {
        Format srt = srt();
        TrackGroupArray groups = groups(srt);
        List<String> lines = SubtitleTrackLog.describeAll(groups, Collections.singleton(srt));

        assertTrue(lines.get(0).contains("selected=yes"));
    }

    @Test
    public void aStreamWithoutTextTracksNamesItsTypes() {
        String summary = SubtitleTrackLog.describeTypes(groups(video(), Format.createAudioSampleFormat("1", MimeTypes.AUDIO_AAC, null,
                Format.NO_VALUE, Format.NO_VALUE, 2, 48000, null, null, 0, null)));

        assertTrue(summary.startsWith("2 groups, formats: "));
        assertTrue(summary.contains("video:video/avc") && summary.contains("audio:audio/mp4a-latm"));
        assertFalse(summary.contains("text:"));
        assertTrue(SubtitleTrackLog.describeAll(groups(video()), Collections.emptySet()).isEmpty());
    }

    @Test
    public void srtAndAssAreTextTracksAndTheSupportCheckIsThePlayersOwn() {
        assertTrue(SubtitleTrackLog.isTextTrack(srt()));
        assertTrue(SubtitleTrackLog.isTextTrack(Format.createTextSampleFormat("3", MimeTypes.TEXT_SSA, 0, "eng")));
        assertFalse(SubtitleTrackLog.isTextTrack(video()));
        assertFalse(SubtitleTrackLog.supported(video()));
    }

    @Test
    public void aTrackWithoutAMimeTypeIsNamedNone() {
        String line = SubtitleTrackLog.describeTypes(groups(Format.createTextSampleFormat("9", null, 0, "eng")));

        assertFalse(line.contains("null"));
    }

    @Test
    public void logTracksWithNullGroupsDoesNotThrow() {
        SubtitleTrackLog.logTracks(null, null);
    }
}
