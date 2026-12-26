package com.liskovsoft.smartyoutubetv2.common.exoplayer.controller;

import android.content.Context;
import android.os.Handler;
import android.os.Looper;

import androidx.annotation.Nullable;

import com.google.android.exoplayer2.C;
import com.google.android.exoplayer2.DefaultLoadControl;
import com.google.android.exoplayer2.ExoPlaybackException;
import com.google.android.exoplayer2.Format;
import com.google.android.exoplayer2.Player;
import com.google.android.exoplayer2.PlayerMessage;
import com.google.android.exoplayer2.Renderer;
import com.google.android.exoplayer2.RendererCapabilities;
import com.google.android.exoplayer2.RendererConfiguration;
import com.google.android.exoplayer2.SimpleExoPlayer;
import com.google.android.exoplayer2.Timeline;
import com.google.android.exoplayer2.source.MediaSource;
import com.google.android.exoplayer2.source.SampleStream;
import com.google.android.exoplayer2.source.SilenceMediaSource;
import com.google.android.exoplayer2.source.TrackGroup;
import com.google.android.exoplayer2.source.TrackGroupArray;
import com.google.android.exoplayer2.text.Cue;
import com.google.android.exoplayer2.text.Subtitle;
import com.google.android.exoplayer2.text.SubtitleDecoder;
import com.google.android.exoplayer2.text.SubtitleDecoderException;
import com.google.android.exoplayer2.text.SubtitleDecoderFactory;
import com.google.android.exoplayer2.text.SubtitleInputBuffer;
import com.google.android.exoplayer2.text.SubtitleOutputBuffer;
import com.google.android.exoplayer2.text.TextOutput;
import com.google.android.exoplayer2.text.TextRenderer;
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

import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;
import org.robolectric.util.ReflectionHelpers;

import java.io.File;
import java.io.IOException;
import java.lang.reflect.Proxy;
import java.util.ArrayList;
import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertTrue;

/**
 * The timing of a film's subtitle from the internet lives in the text renderer (plan run 15, checkpoint b3): the renderer looks the
 * events and the cues up at (position - offset) / scale, the map is set with a player message and is the identity by default, so a new
 * delay or sync is a message and not a new file of the track, and every other track behaves as today. The tests drive the real vendored
 * {@link TextRenderer} with a canned subtitle, and the controller with a player that delivers the messages at once.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class FilmSubtitleTimingTest {
    private static final File FIRST = new File("utubot_film_subtitles/en.vtt");
    private static final File SECOND = new File("utubot_film_subtitles/fr.vtt");
    private static final String EN = "utubot:film:en";
    private static final String FR = "utubot:film:fr";
    /** The file's own track: another language than the internet ones, so the controller tells the picks apart by their id */
    private static final String FILE_TRACK = "2";

    // --- the renderer part ---

    private RecordingTextOutput mOutput;
    private CannedSubtitle mSubtitle;
    private TextRenderer mRenderer;

    // --- the controller part ---

    private Context mContext;
    private ExoPlayerController mController;
    private RecordingPlayer mPlayer;
    private RecordingTextTarget mTarget;
    private TrackGroup mTracks;

    @Before
    public void setUp() throws Exception {
        mOutput = new RecordingTextOutput();
        mSubtitle = new CannedSubtitle();
        mRenderer = new TextRenderer(mOutput, null, new CannedDecoderFactory());
        mRenderer.enable(new RendererConfiguration(C.AUDIO_SESSION_ID_UNSET),
                new Format[]{Format.createTextSampleFormat("t", MimeTypes.TEXT_VTT, Format.NO_VALUE, "en")}, null, 0, false, 0);
        mRenderer.start();

        mContext = RuntimeEnvironment.getApplication();
        PlayerEventListener listener = (PlayerEventListener) Proxy.newProxyInstance(PlayerEventListener.class.getClassLoader(),
                new Class<?>[]{PlayerEventListener.class}, (proxy, method, args) -> method.getReturnType() == boolean.class ? false : null);
        mController = new ExoPlayerController(mContext, listener);
        mPlayer = new RecordingPlayer(mContext);
        mTarget = new RecordingTextTarget();
        mController.setPlayer(mPlayer);
        mController.setTextRenderer(mTarget);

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

    /** The identity map: the events and the cues are looked up at the position the renderer is given, as today */
    @Test
    public void byDefaultTheRendererLooksUpAtThePositionItIsGiven() throws Exception {
        mRenderer.render(2_500_000, 0);

        assertEquals("cue@2", mOutput.lastText());
        assertTrue(mSubtitle.lookups.contains(2_500_000L));
    }

    /** An offset moves the lookup: at 2.5 s a subtitle shifted by +1 s shows its 1.5 s cue */
    @Test
    public void anOffsetMovesTheLookup() throws Exception {
        mRenderer.handleMessage(TextRenderer.MSG_SET_TIMING_MAP, new double[]{1_000_000, 1});
        mRenderer.render(2_500_000, 0);

        assertEquals("cue@1", mOutput.lastText());
        assertTrue(mSubtitle.lookups.contains(1_500_000L));
    }

    /** A scale moves the lookup too: at 4 s a subtitle at scale 2 shows its 2 s cue */
    @Test
    public void aScaleMovesTheLookup() throws Exception {
        mRenderer.handleMessage(TextRenderer.MSG_SET_TIMING_MAP, new double[]{0, 2});
        mRenderer.render(4_000_000, 0);

        assertEquals("cue@2", mOutput.lastText());
        assertTrue(mSubtitle.lookups.contains(2_000_000L));
    }

    /** A change of the map recomputes the next event index and updates the output at once, without a render in between */
    @Test
    public void aChangeOfTheMapUpdatesTheOutputAtOnce() throws Exception {
        mRenderer.render(2_500_000, 0);
        assertEquals("cue@2", mOutput.lastText());

        mRenderer.handleMessage(TextRenderer.MSG_SET_TIMING_MAP, new double[]{1_500_000, 1});

        assertEquals("cue@1", mOutput.lastText()); // 2.5 s - 1.5 s = 1 s, the cue of the 1 s event
        assertTrue(mSubtitle.lookups.contains(1_000_000L));
    }

    /** The identity map again: the lookup is the position itself, so a track that is not synced behaves as today */
    @Test
    public void theIdentityMapAgainLooksUpAtThePosition() throws Exception {
        mRenderer.handleMessage(TextRenderer.MSG_SET_TIMING_MAP, new double[]{1_000_000, 1});
        mRenderer.render(2_500_000, 0);
        assertEquals("cue@1", mOutput.lastText());

        mRenderer.handleMessage(TextRenderer.MSG_SET_TIMING_MAP, new double[]{0, 1});
        mRenderer.render(2_500_000, 0);

        assertEquals("cue@2", mOutput.lastText());
    }

    /** The timing of the selected subtitle goes to the renderer as a player message, in microseconds */
    @Test
    public void theTimingOfTheSelectedSubtitleGoesToTheRenderer() {
        mController.setFilmSubtitle(FIRST, "en", "en");
        announceTracks();
        assertEquals(EN, selectedSubtitleId());

        mController.setFilmSubtitleTiming(2_400, 1.008);

        assertEquals(1, mTarget.maps.size());
        assertEquals(TextRenderer.MSG_SET_TIMING_MAP, mTarget.types.get(0).intValue());
        assertEquals(2_400_000, mTarget.maps.get(0)[0], 0.0);
        assertEquals(1.008, mTarget.maps.get(0)[1], 0.0);
    }

    /** A new delay of the same subtitle is a new message: the source is not opened again and the old map is replaced */
    @Test
    public void aNewDelayIsANewMessageAndNotANewFile() {
        mController.setFilmSubtitle(FIRST, "en", "en");
        announceTracks();
        mController.setFilmSubtitleTiming(2_400, 1);
        assertEquals(1, mPlayer.prepared.size());

        mController.setFilmSubtitle(FIRST, "en", "en"); // the same plain file: a selection only
        mController.setFilmSubtitleTiming(500, 1);

        assertEquals(1, mPlayer.prepared.size()); // the source was not opened again
        assertEquals(2, mTarget.maps.size());
        assertEquals(500_000, mTarget.maps.get(1)[0], 0.0);
    }

    /** A track of the file takes the map back to the identity, and the subtitle's own timing is put back when it is selected again */
    @Test
    public void anyOtherTrackTakesTheMapBackToTheIdentity() {
        mController.setFilmSubtitle(FIRST, "en", "en");
        announceTracks();
        mController.setFilmSubtitleTiming(500, 1);

        mController.selectFormat(subtitleFormat(FILE_TRACK));
        announceTracks();

        assertEquals(2, mTarget.maps.size());
        assertEquals(0, mTarget.maps.get(1)[0], 0.0); // the identity
        assertEquals(1, mTarget.maps.get(1)[1], 0.0);

        mController.setFilmSubtitle(FIRST, "en", "en"); // the subtitle is the pick again
        announceTracks();

        assertEquals(3, mTarget.maps.size());
        assertEquals(500_000, mTarget.maps.get(2)[0], 0.0); // its timing is put back
    }

    /** Off takes the map back to the identity at once */
    @Test
    public void offTakesTheMapBackToTheIdentity() {
        mController.setFilmSubtitle(FIRST, "en", "en");
        announceTracks();
        mController.setFilmSubtitleTiming(2_400, 1);

        mController.setFilmSubtitle(null, "", "");

        assertEquals(2, mTarget.maps.size());
        assertEquals(0, mTarget.maps.get(1)[0], 0.0);
        assertEquals(1, mTarget.maps.get(1)[1], 0.0);
    }

    /** Another subtitle starts from the identity: the map of the one before belongs to it, and the new pick has none of its own yet */
    @Test
    public void anotherPickStartsFromTheIdentity() {
        mController.setFilmSubtitle(FIRST, "en", "en");
        announceTracks();
        mController.setFilmSubtitleTiming(2_400, 1);

        mController.setFilmSubtitle(SECOND, "fr", "fr"); // the source is opened with it
        announceTracks(); // FR is the selection now: the map of EN goes with it

        assertEquals(2, mTarget.maps.size());
        assertEquals(0, mTarget.maps.get(1)[0], 0.0);

        mController.setFilmSubtitleTiming(250, 1);

        assertEquals(3, mTarget.maps.size());
        assertEquals(250_000, mTarget.maps.get(2)[0], 0.0);
    }

    /** A pick that is not from the internet while the source is opening drops the pending selection: the map stays the identity */
    @Test
    public void aFileTrackPickWhileTheSourceIsOpeningKeepsTheIdentity() {
        mController.setFilmSubtitle(FIRST, "en", "en");
        mController.setFilmSubtitleTiming(500, 1); // not selected yet: nothing goes to the renderer

        assertTrue(mTarget.maps.isEmpty());

        mController.selectFormat(subtitleFormat(FILE_TRACK));
        mController.setFilmSubtitle(null, "", "");

        announceTracks(); // the prepared source announces its tracks: the file's track is the selection

        assertTrue(mTarget.maps.isEmpty()); // the identity is the default: no message at all
    }

    private void announceTracks() {
        mController.onTracksChanged(new TrackGroupArray(mTracks), new TrackSelectionArray());
    }

    /** The id of the subtitle track selected now, null when none is (off) */
    @Nullable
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

    private static UtubotFilmPlay film() {
        return new UtubotFilmPlay("tt0111161", "movie", "tt0111161", "The Film", null, 0, 0, "https://h/film.mkv", "Film 1080p", 0, 0);
    }

    /** The words the renderer put out last, as one line ("" for none) */
    private static final class RecordingTextOutput implements TextOutput {
        private final List<String> texts = new ArrayList<>();

        @Override
        public void onCues(List<Cue> cues) {
            StringBuilder text = new StringBuilder();

            for (Cue cue : cues) {
                if (text.length() > 0) {
                    text.append(',');
                }
                text.append(cue.text);
            }

            texts.add(text.toString());
        }

        String lastText() {
            return texts.get(texts.size() - 1);
        }
    }

    /** A subtitle with an event every second from 1 s: the cue of an event reads "cue@<second>" */
    private static final class CannedSubtitle implements Subtitle {
        private final long[] events = {1_000_000, 2_000_000, 3_000_000};
        final List<Long> lookups = new ArrayList<>();

        @Override
        public int getEventTimeCount() {
            return events.length;
        }

        @Override
        public long getEventTime(int index) {
            return events[index];
        }

        @Override
        public int getNextEventTimeIndex(long timeUs) {
            lookups.add(timeUs);

            for (int i = 0; i < events.length; i++) {
                if (events[i] > timeUs) {
                    return i;
                }
            }

            return C.INDEX_UNSET;
        }

        @Override
        public List<Cue> getCues(long timeUs) {
            lookups.add(timeUs);
            List<Cue> cues = new ArrayList<>();

            for (long event : events) {
                if (timeUs >= event && timeUs < event + 1_000_000) {
                    cues.add(new Cue("cue@" + event / 1_000_000));
                }
            }

            return cues;
        }
    }

    /** The one output buffer the fake decoder hands out, carrying {@link CannedSubtitle} */
    private static final class CannedBuffer extends SubtitleOutputBuffer {
        CannedBuffer(Subtitle subtitle) {
            setContent(0, subtitle, 0);
        }

        @Override
        public void release() {
        }
    }

    private final class CannedDecoderFactory implements SubtitleDecoderFactory {
        @Override
        public boolean supportsFormat(Format format) {
            return MimeTypes.TEXT_VTT.equals(format.sampleMimeType);
        }

        @Override
        public SubtitleDecoder createDecoder(Format format) {
            return new CannedDecoder();
        }
    }

    /** A decoder with one canned subtitle and no input: the renderer never reads a source in these tests */
    private final class CannedDecoder implements SubtitleDecoder {
        private final CannedBuffer buffer = new CannedBuffer(mSubtitle);

        @Override
        public void setPositionUs(long positionUs) {
        }

        @Override
        public String getName() {
            return "canned";
        }

        @Override
        public SubtitleInputBuffer dequeueInputBuffer() {
            return null; // the renderer's read loop stops here: the source is never read
        }

        @Override
        public void queueInputBuffer(SubtitleInputBuffer inputBuffer) throws SubtitleDecoderException {
        }

        @Override
        public SubtitleOutputBuffer dequeueOutputBuffer() {
            return buffer;
        }

        @Override
        public void flush() {
        }

        @Override
        public void release() {
        }
    }

    /** A player that counts the sources opened with it, never plays, and delivers the messages to their target at once */
    private static final class RecordingPlayer extends SimpleExoPlayer {
        final List<MediaSource> prepared = new ArrayList<>();

        RecordingPlayer(Context context) {
            super(context,
                    (eventHandler, videoListener, audioListener, textOutput, metadataOutput, drmSessionManager) -> new Renderer[]{new DummyTextRenderer()},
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

        @Override
        public PlayerMessage createMessage(PlayerMessage.Target target) {
            return new PlayerMessage(message -> {
                try {
                    target.handleMessage(message.getType(), message.getPayload());
                } catch (ExoPlaybackException e) {
                    throw new RuntimeException(e);
                }
            }, target, Timeline.EMPTY, 0, new Handler(Looper.getMainLooper()));
        }
    }

    /** The renderer of the player the controller talks to: it records the maps it is told to apply */
    private static final class RecordingTextTarget implements PlayerMessage.Target {
        final List<Integer> types = new ArrayList<>();
        final List<double[]> maps = new ArrayList<>();

        @Override
        public void handleMessage(int messageType, @Nullable Object payload) {
            types.add(messageType);

            if (payload instanceof double[]) {
                maps.add((double[]) payload);
            }
        }
    }

    /** A renderer that does nothing: the player is never prepared with a source, so no renderer reads from one */
    private static final class DummyTextRenderer implements Renderer {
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