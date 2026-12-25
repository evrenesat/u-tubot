package com.liskovsoft.smartyoutubetv2.common.exoplayer.controller;

import android.content.Context;
import android.os.Looper;

import com.google.android.exoplayer2.C;
import com.google.android.exoplayer2.DefaultLoadControl;
import com.google.android.exoplayer2.ExoPlaybackException;
import com.google.android.exoplayer2.Format;
import com.google.android.exoplayer2.Player;
import com.google.android.exoplayer2.Renderer;
import com.google.android.exoplayer2.RendererCapabilities;
import com.google.android.exoplayer2.RendererConfiguration;
import com.google.android.exoplayer2.SimpleExoPlayer;
import com.google.android.exoplayer2.source.MediaSource;
import com.google.android.exoplayer2.source.SampleStream;
import com.google.android.exoplayer2.source.SilenceMediaSource;
import com.google.android.exoplayer2.source.TrackGroup;
import com.google.android.exoplayer2.source.TrackGroupArray;
import com.google.android.exoplayer2.trackselection.DefaultTrackSelector;
import com.google.android.exoplayer2.trackselection.TextTrackInfo;
import com.google.android.exoplayer2.trackselection.TrackSelectionArray;
import com.google.android.exoplayer2.upstream.DefaultBandwidthMeter;
import com.google.android.exoplayer2.util.MediaClock;
import com.google.android.exoplayer2.util.MimeTypes;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.listener.PlayerEventListener;
import com.liskovsoft.smartyoutubetv2.common.exoplayer.selector.FormatItem;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmPlay;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmStart;

import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;
import org.robolectric.shadows.ShadowLog;
import org.robolectric.util.ReflectionHelpers;

import java.io.File;
import java.io.IOException;
import java.lang.reflect.Proxy;
import java.util.ArrayList;
import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

/**
 * What the player does with a film's subtitle pick, with a player attached: a subtitle the open source carries is only selected (no
 * {@code prepare}, no dropped buffer), a pick of a track of the file or of off does not open the source again and drops the pending
 * selection, and the picker's file-track and off picks (a track selection first, then the pick dropped) neither open the source nor
 * flicker the words off and on (UTB-1247, the second review round of PR 737); and the trace line a pick writes holds the language
 * only, never the picker's label of the subtitle's file (UTB-1654).
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class FilmSubtitleLiveSwitchTest {
    private static final File FIRST = new File("utubot_film_subtitles/en.vtt");
    private static final File SECOND = new File("utubot_film_subtitles/fr.vtt");
    private static final String EN = "utubot:film:en";
    private static final String FR = "utubot:film:fr";
    /** The file's own track: another language than the internet ones, so the picker tells them apart by their id and not by language */
    private static final String FILE_TRACK = "2";
    private Context mContext;
    private ExoPlayerController mController;
    private RecordingPlayer mPlayer;
    private TrackGroup mTracks;
    private final List<FormatItem> mTrackSelectedEvents = new ArrayList<>();

    @Before
    public void setUp() {
        mContext = RuntimeEnvironment.getApplication();
        PlayerEventListener listener = (PlayerEventListener) Proxy.newProxyInstance(PlayerEventListener.class.getClassLoader(),
                new Class<?>[]{PlayerEventListener.class}, (proxy, method, args) -> {
                    if ("onTrackSelected".equals(method.getName()) && args != null && args.length == 1 && args[0] instanceof FormatItem) {
                        mTrackSelectedEvents.add((FormatItem) args[0]);
                    }

                    return method.getReturnType() == boolean.class ? false : null;
                });
        mController = new ExoPlayerController(mContext, listener);
        mPlayer = new RecordingPlayer(mContext);
        mController.setPlayer(mPlayer);

        // The tracks of the film's source with the two internet subtitles merged in, as the player announces them
        mTracks = new TrackGroup(
                Format.createTextSampleFormat(EN, MimeTypes.TEXT_VTT, Format.NO_VALUE, "en"),
                Format.createTextSampleFormat(FR, MimeTypes.TEXT_VTT, Format.NO_VALUE, "fr"),
                Format.createTextSampleFormat(FILE_TRACK, MimeTypes.TEXT_VTT, 128_000, "de"));
        DefaultTrackSelector selector = new DefaultTrackSelector();
        selector.onSelectionActivated(TextTrackInfo.subtitles(new TrackGroupArray(mTracks)));
        mController.setTrackSelector(selector);

        mController.setVideo(Video.fromFilm(film()));
        ReflectionHelpers.setField(mController, "mFilmBaseSource", new SilenceMediaSource(1_000_000));
    }

    /** A subtitle the open source carries is selected with a track selection: the source is not opened again (UTB-1247) */
    @Test
    public void aCarriedInternetSubtitle_isSelectedWithoutOpeningTheSource() {
        mController.setFilmSubtitle(FIRST, "en", "en"); // its file is not carried yet: the source is opened with it
        assertEquals(1, mPlayer.prepared.size());
        announceTracks();
        assertEquals(EN, selectedSubtitleId());

        mController.setFilmSubtitle(SECOND, "fr", "fr"); // its file is not carried yet either
        assertEquals(2, mPlayer.prepared.size());
        announceTracks();
        assertEquals(FR, selectedSubtitleId());

        mController.setFilmSubtitle(FIRST, "en", "en"); // carried now: a selection only
        assertEquals(2, mPlayer.prepared.size());
        assertEquals(EN, selectedSubtitleId());
        assertNull(pending());
    }

    /**
     * A pick of a track of the file while the source with the internet subtitle is still opening does not open the source again, and
     * drops the pending selection: when the prepared source announces its tracks, the old internet subtitle does not come back over the
     * pick (a quality switch, an audio-track switch and a retry reach the same pending id the same way).
     */
    @Test
    public void aFileTrackPick_whileTheSourceIsOpening_dropsThePendingPick() {
        mController.setFilmSubtitle(FIRST, "en", "en"); // the source is being opened with it
        assertEquals(1, mPlayer.prepared.size());

        // The viewer changes their mind before the tracks are there: a track of the file
        mController.selectFormat(subtitleFormat(FILE_TRACK));
        mController.setFilmSubtitle(null, "", ""); // the picker's file-track pick reaches the player as null

        assertEquals(1, mPlayer.prepared.size());
        assertNull(pending());

        announceTracks(); // the prepared source announces its tracks
        assertEquals(FILE_TRACK, selectedSubtitleId());
    }

    /** Off does not open the source and turns the words off; the carried subtitle stays one selection away */
    @Test
    public void off_doesNotOpenTheSource_andLeavesTheCarriedSubtitleOneSelectionAway() {
        mController.setFilmSubtitle(FIRST, "en", "en");
        announceTracks();
        assertEquals(EN, selectedSubtitleId());

        mController.setFilmSubtitle(null, "", ""); // the picker's off pick reaches the player as null

        assertEquals(1, mPlayer.prepared.size());
        assertNull(selectedSubtitleId());

        mController.setFilmSubtitle(FIRST, "en", "en");
        assertEquals(1, mPlayer.prepared.size());
        assertEquals(EN, selectedSubtitleId());
    }

    /**
     * The picker's order (UtubotFilmSubtitlesController.choose): the track is selected first, then the pick is dropped. The words do not
     * go off and on between the two, and the source is not opened.
     */
    @Test
    public void thePicksFileTrackAndOff_doNotFlickerTheWords() {
        mController.setFilmSubtitle(FIRST, "en", "en");
        announceTracks();
        assertEquals(EN, selectedSubtitleId());
        mTrackSelectedEvents.clear(); // the selection above is not part of the pick

        // A track of the file: setFormat(track) then setFilmSubtitle(null)
        mController.selectFormat(subtitleFormat(FILE_TRACK));
        mController.setFilmSubtitle(null, "", "");
        assertEquals(1, mTrackSelectedEvents.size());
        assertEquals(FILE_TRACK, mTrackSelectedEvents.get(0).getFormatId());

        // Off: setFormat(SUBTITLE_NONE) then setFilmSubtitle(null)
        mController.selectFormat(FormatItem.SUBTITLE_NONE);
        mController.setFilmSubtitle(null, "", "");
        assertEquals(2, mTrackSelectedEvents.size());
        assertNull(mTrackSelectedEvents.get(1).getFormatId());
        assertEquals(1, mPlayer.prepared.size());
    }

    /**
     * The trace line of a pick holds the language and nothing of the pick: the picker's label of an internet subtitle is its language
     * and the name of its file, which carries the title of the film, and no line of {@code UtubotFilmStart} holds a title (UTB-1654).
     */
    @Test
    public void theSubtitleLineOfAPick_holdsTheLanguageAndNothingOfThePick() {
        ShadowLog.reset();
        UtubotFilmStart.begin("film");
        mController.setFilmSubtitle(FIRST, EN, "en");
        UtubotFilmStart.summary();

        String line = null;

        for (ShadowLog.LogItem item : ShadowLog.getLogsForTag(UtubotFilmStart.TAG)) {
            if (item.msg.startsWith(UtubotFilmStart.PHASE_SUBTITLE)) {
                line = item.msg;
            }
        }

        assertNotNull(line);
        assertTrue(line, line.endsWith("reopened en"));
        assertFalse(line, line.contains("English"));
        assertFalse(line, line.contains(".vtt"));
        assertFalse(line, line.contains("The Film"));
    }

    private void announceTracks() {
        mController.onTracksChanged(new TrackGroupArray(mTracks), new TrackSelectionArray());
    }

    /** The id of the subtitle track selected now, null when none is (off) */
    private String selectedSubtitleId() {
        FormatItem selected = mController.getSubtitleFormat();

        return selected == null ? null : selected.getFormatId();
    }

    private FormatItem subtitleFormat(String id) {
        for (FormatItem item : mController.getSubtitleFormats()) {
            if (id.equals(item.getFormatId())) {
                return item;
            }
        }

        throw new AssertionError("No subtitle track with the id " + id);
    }

    private String pending() {
        return ReflectionHelpers.getField(mController, "mFilmSelectPendingId");
    }

    private static UtubotFilmPlay film() {
        return new UtubotFilmPlay("tt0111161", "movie", "tt0111161", "The Film", null, 0, 0, "https://h/film.mkv", "Film 1080p", 0, 0);
    }

    /** A player that counts the sources opened with it and never plays: the test is about what the controller asks of the player */
    private static final class RecordingPlayer extends SimpleExoPlayer {
        final List<MediaSource> prepared = new ArrayList<>();

        RecordingPlayer(Context context) {
            super(context,
                    (eventHandler, videoListener, audioListener, textOutput, metadataOutput, drmSessionManager) -> new Renderer[]{new TextRenderer()},
                    new DefaultTrackSelector(),
                    new DefaultLoadControl(),
                    new DefaultBandwidthMeter.Builder(context).build(),
                    null,
                    Looper.getMainLooper());
        }

        @Override
        public void prepare(MediaSource mediaSource) {
            prepare(mediaSource, true, true);
        }

        @Override
        public void prepare(MediaSource mediaSource, boolean resetPosition, boolean resetState) {
            prepared.add(mediaSource);
        }

        @Override
        public int getPlaybackState() {
            return Player.STATE_BUFFERING; // as if the film were playing: not idle
        }
    }

    /** A renderer that does nothing: the player is never prepared with a source, so no renderer reads from one */
    private static final class TextRenderer implements Renderer {
        @Override
        public int getTrackType() {
            return C.TRACK_TYPE_TEXT;
        }

        @Override
        public RendererCapabilities getCapabilities() {
            return new RendererCapabilities() {
                @Override
                public int getTrackType() {
                    return C.TRACK_TYPE_TEXT;
                }

                @Override
                public int supportsFormat(Format format) {
                    return FORMAT_HANDLED;
                }

                @Override
                public int supportsMixedMimeTypeAdaptation() {
                    return 0;
                }
            };
        }

        @Override
        public void setIndex(int index) {
        }

        @Override
        public MediaClock getMediaClock() {
            return null;
        }

        @Override
        public int getState() {
            return STATE_DISABLED;
        }

        @Override
        public void enable(RendererConfiguration configuration, Format[] formats, SampleStream stream, long positionUs, boolean joining,
                long offsetUs) throws ExoPlaybackException {
        }

        @Override
        public void start() throws ExoPlaybackException {
        }

        @Override
        public void replaceStream(Format[] formats, SampleStream stream, long offsetUs) throws ExoPlaybackException {
        }

        @Override
        public SampleStream getStream() {
            return null;
        }

        @Override
        public boolean hasReadStreamToEnd() {
            return true;
        }

        @Override
        public long getReadingPositionUs() {
            return 0;
        }

        @Override
        public void setCurrentStreamFinal() {
        }

        @Override
        public boolean isCurrentStreamFinal() {
            return false;
        }

        @Override
        public void maybeThrowStreamError() throws IOException {
        }

        @Override
        public void resetPosition(long positionUs) throws ExoPlaybackException {
        }

        @Override
        public void render(long positionUs, long elapsedRealtimeUs) throws ExoPlaybackException {
        }

        @Override
        public boolean isReady() {
            return true;
        }

        @Override
        public boolean isEnded() {
            return false;
        }

        @Override
        public void stop() throws ExoPlaybackException {
        }

        @Override
        public void disable() {
        }

        @Override
        public void reset() {
        }

        @Override
        public void handleMessage(int messageType, Object payload) throws ExoPlaybackException {
        }
    }
}