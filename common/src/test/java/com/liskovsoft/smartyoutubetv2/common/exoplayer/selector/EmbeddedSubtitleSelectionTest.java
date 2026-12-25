package com.liskovsoft.smartyoutubetv2.common.exoplayer.selector;

import android.util.Pair;

import com.google.android.exoplayer2.Format;
import com.google.android.exoplayer2.source.TrackGroup;
import com.google.android.exoplayer2.source.TrackGroupArray;
import com.google.android.exoplayer2.trackselection.DefaultTrackSelector;
import com.google.android.exoplayer2.trackselection.TrackSelection.Definition;
import com.google.android.exoplayer2.util.MimeTypes;
import com.liskovsoft.smartyoutubetv2.common.exoplayer.selector.track.MediaTrack;

import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;

import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertSame;

/**
 * Two tracks of a file in one language (an English track and a forced or SDH one): the pick is the track its id names, not the first
 * one of the language (UTB-2266). The ids of a file are its track numbers, so a saved choice resolves by id too, without group
 * indices.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class EmbeddedSubtitleSelectionTest {
    private static final Format EN_FIRST = text("3", "en");
    private static final Format EN_SECOND = text("4", "en");
    private static final Format FR = text("5", "fr");

    private TrackSelectorManager mManager;

    @Before
    public void setUp() {
        mManager = new TrackSelectorManager(RuntimeEnvironment.getApplication());
    }

    @Test
    public void secondTrackOfTheSameLanguage_isPickedWhenTheViewerPicksIt() {
        assertSame(EN_SECOND, select(picked(EN_SECOND, 1, 0), EN_FIRST, EN_SECOND, FR));
    }

    @Test
    public void firstTrack_isStillPickedWhenTheViewerPicksIt() {
        assertSame(EN_FIRST, select(picked(EN_FIRST, 0, 0), EN_FIRST, EN_SECOND, FR));
    }

    @Test
    public void savedPick_isResolvedByIdWithoutGroupIndices() {
        assertSame(EN_SECOND, select(saved(EN_SECOND), EN_FIRST, EN_SECOND, FR));
    }

    @Test
    public void trackWithNoId_isStillPickedByLanguage() {
        assertSame(EN_FIRST, select(saved(text(null, "en")), EN_FIRST, EN_SECOND, FR));
    }

    @Test
    public void idOfATrackThatIsNotThere_fallsBackToTheLanguage() {
        assertSame(EN_FIRST, select(saved(text("9", "en")), EN_FIRST, EN_SECOND, FR));
    }

    @Test
    public void idOfATrackOfAnotherLanguage_isNotPicked() {
        assertSame(FR, select(saved(text("3", "fr")), EN_FIRST, EN_SECOND, FR));
    }

    private Format select(MediaTrack origin, Format... formats) {
        mManager.selectTrack(origin);

        Pair<Definition, MediaTrack> selection = mManager.onSelectSubtitleTrack(groups(formats), DefaultTrackSelector.Parameters.DEFAULT);

        assertNotNull(selection);
        return selection.second.format;
    }

    private static TrackGroupArray groups(Format... formats) {
        TrackGroup[] groups = new TrackGroup[formats.length];

        for (int i = 0; i < formats.length; i++) {
            groups[i] = new TrackGroup(formats[i]);
        }

        return new TrackGroupArray(groups);
    }

    /** A track as the picker hands it over: the one of the list, with its place in it */
    private static MediaTrack picked(Format format, int groupIndex, int trackIndex) {
        MediaTrack track = saved(format);
        track.groupIndex = groupIndex;
        track.trackIndex = trackIndex;
        return track;
    }

    /** A track as the saved choice rebuilds it: its format and id only */
    private static MediaTrack saved(Format format) {
        MediaTrack track = MediaTrack.forRendererIndex(TrackSelectorManager.RENDERER_INDEX_SUBTITLE);
        track.format = format;
        return track;
    }

    private static Format text(String id, String language) {
        return Format.createTextSampleFormat(id, MimeTypes.TEXT_VTT, 0, language);
    }
}