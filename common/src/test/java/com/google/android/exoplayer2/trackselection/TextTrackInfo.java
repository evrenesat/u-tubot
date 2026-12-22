package com.google.android.exoplayer2.trackselection;

import com.google.android.exoplayer2.C;
import com.google.android.exoplayer2.RendererCapabilities;
import com.google.android.exoplayer2.source.TrackGroupArray;
import com.google.android.exoplayer2.trackselection.MappingTrackSelector.MappedTrackInfo;

import java.util.Arrays;

/**
 * A {@link MappedTrackInfo} with one text renderer at the subtitle renderer index, so the track selection of a player that was never
 * prepared can be tested (the constructor is package-private, hence this class in the same package).
 */
public final class TextTrackInfo {
    /** The renderer index the track selector manager reads the subtitle tracks from */
    public static final int SUBTITLE_RENDERER = 2;

    private TextTrackInfo() {
    }

    public static MappedTrackInfo subtitles(TrackGroupArray groups) {
        int[][][] supports = new int[][][]{new int[][]{}, new int[][]{}, new int[groups.length][]};

        for (int g = 0; g < groups.length; g++) {
            supports[SUBTITLE_RENDERER][g] = new int[groups.get(g).length];
            Arrays.fill(supports[SUBTITLE_RENDERER][g], RendererCapabilities.FORMAT_HANDLED);
        }

        return new MappedTrackInfo(
                new int[]{C.TRACK_TYPE_VIDEO, C.TRACK_TYPE_AUDIO, C.TRACK_TYPE_TEXT},
                new TrackGroupArray[]{TrackGroupArray.EMPTY, TrackGroupArray.EMPTY, groups},
                new int[]{0, 0, 0},
                supports,
                TrackGroupArray.EMPTY);
    }
}