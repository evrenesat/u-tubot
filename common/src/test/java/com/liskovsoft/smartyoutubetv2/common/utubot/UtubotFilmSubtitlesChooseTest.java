package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;

import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.app.views.PlaybackView;
import com.liskovsoft.smartyoutubetv2.common.exoplayer.selector.ExoFormatItem;
import com.liskovsoft.smartyoutubetv2.common.exoplayer.selector.FormatItem;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmSubtitles.Choice;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotSubtitlePicker.Entry;

import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;

import java.lang.reflect.Method;
import java.lang.reflect.Proxy;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

/**
 * The picker's picks of a track of the file and of off reach the player in one order: the track is selected first, then the internet
 * subtitle pick is dropped (so the words change without the source being opened again, and the dropped pick cannot come back over the
 * track). The reverse order would turn the words off and on between the two calls (UTB-1247, the second review round of PR 737).
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotFilmSubtitlesChooseTest {
    private final List<String> mCalls = new ArrayList<>();
    private final FormatItem mFileTrack = ExoFormatItem.fromSubtitleParams("de");
    private Context mContext;
    private UtubotFilmSubtitlesController mController;

    @Before
    public void setUp() {
        mContext = RuntimeEnvironment.getApplication();
        mController = new UtubotFilmSubtitlesController() {
            @Override
            public PlaybackView getPlayer() {
                return (PlaybackView) Proxy.newProxyInstance(PlaybackView.class.getClassLoader(),
                        new Class<?>[]{PlaybackView.class}, (proxy, method, args) -> {
                            if ("setFormat".equals(method.getName())) {
                                mCalls.add(args[0] == mFileTrack ? "setFormat(fileTrack)"
                                        : args[0] == FormatItem.SUBTITLE_NONE ? "setFormat(off)" : "setFormat(?)");
                            } else if ("setFilmSubtitle".equals(method.getName())) {
                                mCalls.add("setFilmSubtitle(" + args[0] + ")");
                            }

                            return method.getReturnType() == boolean.class ? false : null;
                        });
            }

            @Override
            public Context getContext() {
                return mContext;
            }
        };
    }

    /** A track of the file: setFormat(track) before setFilmSubtitle(null), the internet pick only dropped afterwards */
    @Test
    public void aTrackOfTheFileIsSelectedBeforeTheInternetPickIsDropped() throws Exception {
        choose(new Entry(Choice.EMBEDDED, "2", "de", "German", false, false, mFileTrack), null);

        assertEquals(Arrays.asList("setFormat(fileTrack)", "setFilmSubtitle(null)"), mCalls);
    }

    /** Off: the words go off (setFormat) and the internet pick is dropped afterwards, never before */
    @Test
    public void offIsSetBeforeTheInternetPickIsDropped() throws Exception {
        choose(new Entry(Choice.OFF, "", "", "Off", false, false, null), null);

        assertEquals(Arrays.asList("setFormat(off)", "setFilmSubtitle(null)"), mCalls);
    }

    /** An image track (PGS, VobSub): the pick is refused, so nothing reaches the player and nothing is stored; the earlier choice stands */
    @Test
    public void anImageTrackIsRefusedAndChangesNothing() throws Exception {
        choose(new Entry(Choice.EMBEDDED, "p1", "eng", "English: image subtitles (not supported)", false, false, true, mFileTrack), null);

        assertTrue(mCalls.isEmpty());
        assertNull(new UtubotFilmSubtitles.Store(mContext).get("tt0111161"));
    }

    /** A picture track the player's decoders draw (PGS): the pick is kept and reaches the player like any other track (UTB-2266) */
    @Test
    public void aPictureTrackThePlayerDrawsIsPicked() throws Exception {
        choose(new Entry(Choice.EMBEDDED, "p1", "eng", "English", false, false, false, mFileTrack), null);

        assertEquals(Arrays.asList("setFormat(fileTrack)", "setFilmSubtitle(null)"), mCalls);
        assertEquals("p1", new UtubotFilmSubtitles.Store(mContext).get("tt0111161").id);
    }

    private void choose(Entry entry, Choice current) throws Exception {
        Method choose = UtubotFilmSubtitlesController.class.getDeclaredMethod("choose", Video.class, Entry.class, Choice.class);
        choose.setAccessible(true);
        choose.invoke(mController, Video.fromFilm(film()), entry, current);
    }

    private static UtubotFilmPlay film() {
        return new UtubotFilmPlay("tt0111161", "movie", "tt0111161", "The Film", null, 0, 0, "https://h/film.mkv", "Film 1080p", 0, 0);
    }
}