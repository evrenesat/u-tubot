package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.app.Application;
import android.content.Context;
import android.os.Looper;

import androidx.annotation.Nullable;

import com.liskovsoft.smartyoutubetv2.common.R;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.OptionCategory;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.OptionItem;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.AppDialogPresenter;
import com.liskovsoft.smartyoutubetv2.common.app.views.PlaybackView;
import com.liskovsoft.smartyoutubetv2.common.exoplayer.selector.FormatItem;
import com.liskovsoft.smartyoutubetv2.common.prefs.PlayerData;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmSubtitles.Choice;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotSubtitlePicker.Entry;

import org.junit.After;
import org.junit.Before;
import org.junit.Rule;
import org.junit.Test;
import org.junit.rules.TemporaryFolder;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;
import org.robolectric.shadows.ShadowToast;

import java.io.File;
import java.lang.reflect.Field;
import java.lang.reflect.Proxy;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;
import static org.robolectric.Shadows.shadowOf;

/**
 * The "Sync this subtitle" button of the Subtitles dialog and what happens when it is pressed: the job is asked once (POST) and then
 * polled (GET), the film keeps playing (nothing of the player is touched while waiting), a done answer with a shift and high
 * confidence is stored on the choice and applied at once, any other answer shows the server's line and changes nothing, and
 * "Undo sync" takes the sync back off. The tests run against their own stub server (the sync routes of the plan may not be on main
 * yet), as {@link UtubotFilmSubtitlesOpenTest} does.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 33, application = Application.class)
public class UtubotFilmSubtitlesSyncButtonTest {
    private static final String SERIES = "tt0111161";
    private static final String SUB = "sub-tur";
    private static final String VTT = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\nMerhaba\n";
    private static final String DONE_SHIFT =
            "{\"state\":\"done\",\"verdict\":\"shift\",\"offset_ms\":2400,\"scale\":1,\"confidence\":\"high\",\"message\":\"Shifted +2.4 s\"}";

    private final Context mContext = RuntimeEnvironment.getApplication();
    @Rule
    public final TemporaryFolder mFolder = new TemporaryFolder();
    private final List<FormatItem> mTracks = new ArrayList<>();
    private final List<File> mFilmSubtitles = new ArrayList<>();
    /** The timing calls the player got, as {offsetMs, scale} */
    private final List<double[]> mTimings = new CopyOnWriteArrayList<>();
    private final List<String> mPlayerCalls = new CopyOnWriteArrayList<>();
    private final Video mVideo = new Video();
    private PlaybackView mPlayer;
    private AppDialogPresenter mPreviousDialog;
    private TestDialog mDialog;
    private TinyHttpServer mServer;

    @Before
    public void setUp() throws Exception {
        mPlayer = player();
        ShadowToast.reset();
        UtubotPlayerLog.useForTesting(UtubotPlayerLog.createForTesting(mFolder.getRoot(), 64, 64 * 1024, 1));
        mPreviousDialog = (AppDialogPresenter) getStatic(AppDialogPresenter.class, "sInstance");
        mDialog = new TestDialog(mContext);
        setStatic(AppDialogPresenter.class, "sInstance", mDialog);
    }

    @After
    public void tearDown() throws Exception {
        setStatic(AppDialogPresenter.class, "sInstance", mPreviousDialog);
        UtubotSettings.instance(mContext).setUrl("");

        if (mServer != null) {
            mServer.stop();
        }

        UtubotPlayerLog.useForTesting(null);
    }

    /** The dialog offers "Sync this subtitle" only for a subtitle from the internet, and the Delay list stays */
    @Test
    public void theSyncButtonIsOfferedForAnInternetSubtitleAndNotForATrackOfTheFile() throws Exception {
        stub();
        new UtubotFilmSubtitles.Store(mContext).set(SERIES, new Choice(Choice.EXTERNAL, SUB, "tur", 0));
        playFilm();

        try {
            openDialog();
            assertNotNull(button("Sync this subtitle"));
            assertNotNull(category(R.string.utubot_films_subtitles_delay)); // the Delay list stays
            assertNotNull(button("Request subtitles"));
        } finally {
            stopServer();
        }

        new UtubotFilmSubtitles.Store(mContext).set(SERIES, new Choice(Choice.EMBEDDED, "0:3", "eng", 0));
        mDialog.reset();

        try {
            openDialog();
            assertNull(button("Sync this subtitle"));
        } finally {
            stopServer();
        }
    }

    /** A choice that carries a sync offers "Undo sync (+2.4 s)" instead */
    @Test
    public void aSyncedChoiceOffersUndoSyncWithTheOffset() throws Exception {
        stub();
        new UtubotFilmSubtitles.Store(mContext).set(SERIES, new Choice(Choice.EXTERNAL, SUB, "tur", 0).withSync(2_400, 1));
        playFilm();

        try {
            openDialog();
            assertEquals(mContext.getString(R.string.utubot_films_subtitles_sync_undo, "+2.4 s"),
                    button("Undo sync").getTitle().toString());
        } finally {
            stopServer();
        }
    }

    /** A scale-only sync has offset 0: the undo names it "+0.0 s", never "-0.0 s" (the review's r1, finding 4) */
    @Test
    public void aScaleOnlySyncNamesTheUndoWithZeroOffset() throws Exception {
        stub();
        new UtubotFilmSubtitles.Store(mContext).set(SERIES, new Choice(Choice.EXTERNAL, SUB, "tur", 0).withSync(0, 1.008));
        playFilm();

        try {
            openDialog();
            assertEquals(mContext.getString(R.string.utubot_films_subtitles_sync_undo, "+0.0 s"),
                    button("Undo sync").getTitle().toString());
        } finally {
            stopServer();
        }
    }

    /**
     * Press Sync: the job is started (POST with the stream's address in the body) and polled; the done answer with a shift and high
     * confidence is stored on the choice with the delay dropped to 0 and applied at once — the player gets the plain file and the
     * timing (2400 ms, scale 1), never a retimed copy. The film keeps playing: nothing of the player is touched while waiting.
     */
    @Test
    public void pressingSyncAppliesTheServersShiftWhileTheFilmPlays() throws Exception {
        stub();
        AtomicInteger starts = new AtomicInteger();
        AtomicInteger polls = new AtomicInteger();
        syncRoutes(starts, polls, request -> "POST".equals(request.method)
                ? new TinyHttpServer.Response(200, "{\"state\":\"waiting\"}")
                : new TinyHttpServer.Response(200, DONE_SHIFT));
        new UtubotFilmSubtitles.Store(mContext).set(SERIES, new Choice(Choice.EXTERNAL, SUB, "tur", 0));
        playFilm();
        TestController controller = new TestController();

        try {
            openDialog(controller);
            int callsBefore = mPlayerCalls.size();
            button("Sync this subtitle").onSelect(true);
            awaitFilmSubtitles(1);

            assertEquals(1, starts.get());
            assertTrue(polls.get() >= 1);
            Choice stored = new UtubotFilmSubtitles.Store(mContext).get(SERIES);
            assertNotNull(stored);
            assertEquals(2_400, stored.syncMs);
            assertEquals(1, stored.syncScale, 0.0);
            assertEquals(0, stored.delayMs);
            assertEquals(UtubotFilmSubtitles.file(mContext, mVideo.film.videoId(), SUB), mFilmSubtitles.get(0));
            assertFalse(mFilmSubtitles.get(0).getName(), mFilmSubtitles.get(0).getName().contains("sync"));
            String text = new String(Files.readAllBytes(mFilmSubtitles.get(0).toPath()), StandardCharsets.UTF_8);
            assertTrue(text, text.contains("00:00:01.000 --> 00:00:02.000")); // the plain cues, unretimed
            assertEquals(1, mTimings.size());
            assertEquals(2_400, mTimings.get(0)[0], 0.0); // the sync is the renderer's timing map
            assertEquals(1, mTimings.get(0)[1], 0.0);
            assertEquals(mContext.getString(R.string.utubot_films_subtitles_sync_applied), ShadowToast.getTextOfLatestToast());
            assertTrue(logged("subtitle.sync.start"));
            assertTrue(logged("subtitle.sync.done shift 2400 ms"));

            for (int i = callsBefore; i < mPlayerCalls.size(); i++) { // the film was not paused or touched while waiting
                String call = mPlayerCalls.get(i);

                if (!"setFilmSubtitle".equals(call) && !"setFilmSubtitleTiming".equals(call) && !"getDurationMs".equals(call)
                        && !"getAudioFormat".equals(call) && !"getSubtitleFormats".equals(call) && !"getSubtitleFormat".equals(call)
                        && !"getVideoFormats".equals(call)) {
                    throw new AssertionError("The player was touched while the sync ran: " + call);
                }
            }
        } finally {
            stopServer();
        }
    }

    /** A delay on top of the sync: the timing stacks sync + delay and the file stays the plain one, and the sync stays on the choice */
    @Test
    public void aDelayOnASyncedChoiceKeepsTheSyncAndStacksOnTop() throws Exception {
        stub();
        syncRoutes(null, null, request -> "POST".equals(request.method)
                ? new TinyHttpServer.Response(200, "{\"state\":\"waiting\"}")
                : new TinyHttpServer.Response(200, DONE_SHIFT));
        new UtubotFilmSubtitles.Store(mContext).set(SERIES, new Choice(Choice.EXTERNAL, SUB, "tur", 0));
        playFilm();
        TestController controller = new TestController();

        try {
            openDialog(controller);
            button("Sync this subtitle").onSelect(true);
            awaitFilmSubtitles(1);
            Choice synced = new UtubotFilmSubtitles.Store(mContext).get(SERIES);
            assertTrue(synced.hasSync());

            // the delay list of the dialog: +250 ms on the synced choice
            OptionItem step = null;

            for (OptionItem item : category(R.string.utubot_films_subtitles_delay).options) {
                if ("+0.25 s".equals(item.getTitle().toString())) {
                    step = item;
                }
            }

            assertNotNull(step);
            mFilmSubtitles.clear();
            mTimings.clear();
            step.onSelect(true);
            awaitFilmSubtitles(1);
            Choice moved = new UtubotFilmSubtitles.Store(mContext).get(SERIES);
            assertEquals(2_400, moved.syncMs); // the sync stays
            assertEquals(250, moved.delayMs);
            assertEquals(UtubotFilmSubtitles.file(mContext, mVideo.film.videoId(), SUB), mFilmSubtitles.get(0)); // the plain file
            String text = new String(Files.readAllBytes(mFilmSubtitles.get(0).toPath()), StandardCharsets.UTF_8);
            assertTrue(text, text.contains("00:00:01.000 --> 00:00:02.000")); // unretimed: the timing is the renderer's
            assertEquals(1, mTimings.size());
            assertEquals(2_650, mTimings.get(0)[0], 0.0); // 2.4 s + 0.25 s in one offset
            assertEquals(1, mTimings.get(0)[1], 0.0);
        } finally {
            stopServer();
        }
    }

    /** Choosing another subtitle carries the delay as today and never the sync */
    @Test
    public void choosingAnotherSubtitleCarriesTheDelayAndNeverTheSync() throws Exception {
        stub();
        new UtubotFilmSubtitles.Store(mContext).set(SERIES, new Choice(Choice.EXTERNAL, SUB, "tur", 250).withSync(2_400, 1));
        playFilm();
        TestController controller = new TestController();

        try {
            controller.choose(mVideo, new Entry(Choice.EXTERNAL, "sub-eng", "eng", "English", false, false, null),
                    new UtubotFilmSubtitles.Store(mContext).get(SERIES));
            awaitFilmSubtitles(1);
            Choice chosen = new UtubotFilmSubtitles.Store(mContext).get(SERIES);

            assertEquals("sub-eng", chosen.id);
            assertEquals(250, chosen.delayMs);
            assertFalse(chosen.hasSync()); // the sync of the other subtitle is not carried over
            assertEquals(0, chosen.syncMs);
            assertEquals(1, chosen.syncScale, 0.0);
        } finally {
            stopServer();
        }
    }

    /** Undo: the sync comes off the choice, it is stored and applied (the timing goes back to the identity), and the line says so */
    @Test
    public void undoSyncTakesTheSyncBackOffAndAppliesThePlainSubtitle() throws Exception {
        stub();
        Choice synced = new Choice(Choice.EXTERNAL, SUB, "tur", 0).withSync(2_400, 1);
        new UtubotFilmSubtitles.Store(mContext).set(SERIES, synced);
        playFilm();
        File plain = UtubotFilmSubtitles.file(mContext, mVideo.film.videoId(), SUB);
        Files.createDirectories(plain.getParentFile().toPath());
        Files.write(plain.toPath(), VTT.getBytes(StandardCharsets.UTF_8));
        TestController controller = new TestController();

        try {
            openDialog(controller);
            OptionItem undo = button("Undo sync");
            assertNotNull(undo);
            undo.onSelect(true);
            awaitFilmSubtitles(1);
            Choice plainChoice = new UtubotFilmSubtitles.Store(mContext).get(SERIES);

            assertFalse(plainChoice.hasSync());
            assertEquals(0, plainChoice.syncMs);
            assertEquals(1, plainChoice.syncScale, 0.0);
            assertEquals(mContext.getString(R.string.utubot_films_subtitles_sync_undone), ShadowToast.getTextOfLatestToast());
            assertTrue(logged("subtitle.sync.undo"));
            String text = new String(Files.readAllBytes(mFilmSubtitles.get(0).toPath()), StandardCharsets.UTF_8);
            assertTrue(text, text.contains("00:00:01.000 --> 00:00:02.000")); // the plain cues, unretimed
            assertFalse(mFilmSubtitles.get(0).getName(), mFilmSubtitles.get(0).getName().contains("sync"));
            assertEquals(1, mTimings.size());
            assertEquals(0, mTimings.get(0)[0], 0.0); // the map is the identity again
            assertEquals(1, mTimings.get(0)[1], 0.0);
        } finally {
            stopServer();
        }
    }

    /** A shift the server is not sure of: the TV asks, nothing changes before the answer, and Apply does what a sure answer does */
    @Test
    public void anUnsureShiftIsAskedForAndAppliedOnlyAfterYes() throws Exception {
        TestController controller = pressSyncWithAnUnsureShift();

        try {
            assertEquals(0, new UtubotFilmSubtitles.Store(mContext).get(SERIES).syncMs); // nothing changed yet
            assertTrue(mFilmSubtitles.isEmpty());
            assertNotNull(button("It looks like the subtitles come 2.4 s too early")); // the server's line above the answers
            assertTrue(logged("subtitle.sync.ask 2400 ms"));
            assertEquals("Apply +2.4 s", mDialog.focused.getTitle().toString()); // a remote can answer at once

            button("Apply +2.4 s").onSelect(true);
            awaitFilmSubtitles(1);
            assertEquals(2_400, new UtubotFilmSubtitles.Store(mContext).get(SERIES).syncMs);
            assertEquals(2_400, mTimings.get(0)[0], 0.0);
            assertEquals(mContext.getString(R.string.utubot_films_subtitles_sync_applied), ShadowToast.getTextOfLatestToast());
            mDialog.reset();
            openDialog(controller);
            assertNotNull(button("Undo sync (+2.4 s)"));
        } finally {
            stopServer();
        }
    }

    /** "Keep as it is", and an Apply that comes after another pick, change nothing */
    @Test
    public void anUnsureShiftChangesNothingAfterNoOrAfterAnotherPick() throws Exception {
        TestController controller = pressSyncWithAnUnsureShift();

        try {
            button("Keep as it is").onSelect(true);
            assertEquals(0, new UtubotFilmSubtitles.Store(mContext).get(SERIES).syncMs);
            assertTrue(mFilmSubtitles.isEmpty());

            controller.choose(mVideo, new Entry(Choice.EXTERNAL, "sub-eng", "eng", "English", false, false, null),
                    new UtubotFilmSubtitles.Store(mContext).get(SERIES));
            awaitFilmSubtitles(1);
            button("Apply +2.4 s").onSelect(true);
            Choice chosen = new UtubotFilmSubtitles.Store(mContext).get(SERIES);
            assertEquals("sub-eng", chosen.id);
            assertFalse(chosen.hasSync());
        } finally {
            stopServer();
        }
    }

    /** The film plays, Sync is pressed and the server answers a shift with medium confidence: returns with the question shown */
    private TestController pressSyncWithAnUnsureShift() throws Exception {
        stub();
        syncRoutes(null, null, request -> "POST".equals(request.method)
                ? new TinyHttpServer.Response(200, "{\"state\":\"waiting\"}")
                : new TinyHttpServer.Response(200, "{\"state\":\"done\",\"verdict\":\"shift\",\"offset_ms\":2400,\"scale\":1,"
                        + "\"confidence\":\"medium\",\"message\":\"It looks like the subtitles come 2.4 s too early, but this is not certain.\"}"));
        new UtubotFilmSubtitles.Store(mContext).set(SERIES, new Choice(Choice.EXTERNAL, SUB, "tur", 0));
        playFilm();
        TestController controller = new TestController();
        openDialog(controller);
        OptionItem sync = button("Sync this subtitle");
        mDialog.reset();
        sync.onSelect(true);
        long deadline = System.currentTimeMillis() + 15_000;

        while (button("Apply") == null && System.currentTimeMillis() < deadline) {
            shadowOf(Looper.getMainLooper()).idle();
            Thread.sleep(10);
        }

        assertNotNull("The question never came", button("Apply +2.4 s"));
        return controller;
    }

    /** Any other answer: the server's message as written and nothing changes */
    @Test
    public void anUnsureAnswerShowsTheServersLineAndChangesNothing() throws Exception {
        stub();
        syncRoutes(null, null, request -> "POST".equals(request.method)
                ? new TinyHttpServer.Response(200, "{\"state\":\"waiting\"}")
                : new TinyHttpServer.Response(200,
                        "{\"state\":\"done\",\"verdict\":\"uncertain\",\"confidence\":\"low\",\"message\":\"Not sure which cut this is\"}"));
        new UtubotFilmSubtitles.Store(mContext).set(SERIES, new Choice(Choice.EXTERNAL, SUB, "tur", 0));
        playFilm();
        TestController controller = new TestController();

        try {
            openDialog(controller);
            button("Sync this subtitle").onSelect(true);
            awaitToast("Not sure which cut this is");
            Choice stored = new UtubotFilmSubtitles.Store(mContext).get(SERIES);

            assertEquals(0, stored.syncMs); // nothing changed
            assertEquals(1, stored.syncScale, 0.0);
            assertTrue(mFilmSubtitles.isEmpty());
            assertTrue(logged("subtitle.sync.done uncertain 0 ms"));
        } finally {
            stopServer();
        }
    }

    /** A failed job: the server's line is shown, the reason is logged, nothing changes */
    @Test
    public void aFailedJobShowsTheServersLine() throws Exception {
        stub();
        syncRoutes(null, null, request -> "POST".equals(request.method)
                ? new TinyHttpServer.Response(200, "{\"state\":\"waiting\"}")
                : new TinyHttpServer.Response(200,
                        "{\"state\":\"failed\",\"reason\":\"no_audio\",\"message\":\"The film has no audio to listen to\"}"));
        new UtubotFilmSubtitles.Store(mContext).set(SERIES, new Choice(Choice.EXTERNAL, SUB, "tur", 0));
        playFilm();
        TestController controller = new TestController();

        try {
            openDialog(controller);
            button("Sync this subtitle").onSelect(true);
            awaitToast("The film has no audio to listen to");

            assertTrue(logged("subtitle.sync.failed no_audio"));
            assertTrue(mFilmSubtitles.isEmpty());
        } finally {
            stopServer();
        }
    }

    /**
     * A pick made while the job runs wins (the review's r1, finding 1): the viewer chose another subtitle, so the finished answer is
     * dropped — the store keeps the pick, no synced file is applied and nothing is logged as done.
     */
    @Test
    public void aPickDuringTheSyncDropsTheAnswer() throws Exception {
        stub();
        AtomicInteger polls = new AtomicInteger();
        AtomicBoolean finished = new AtomicBoolean();
        syncRoutes(null, polls, request -> "POST".equals(request.method)
                ? new TinyHttpServer.Response(200, "{\"state\":\"waiting\"}")
                : new TinyHttpServer.Response(200, finished.get() ? DONE_SHIFT : "{\"state\":\"waiting\"}"));
        new UtubotFilmSubtitles.Store(mContext).set(SERIES, new Choice(Choice.EXTERNAL, SUB, "tur", 0));
        playFilm();
        TestController controller = new TestController();

        try {
            openDialog(controller);
            button("Sync this subtitle").onSelect(true);
            awaitPolls(polls, 2); // the job started and is polling
            controller.choose(mVideo, new Entry(Choice.EXTERNAL, "sub-eng", "eng", "English", false, false, null),
                    new UtubotFilmSubtitles.Store(mContext).get(SERIES));
            awaitFilmSubtitles(1); // the pick is applied
            finished.set(true); // the job finishes after the pick
            awaitPolls(polls, 3); // the finished answer is served
            settle(); // a wrongly applied answer would have landed by now

            Choice stored = new UtubotFilmSubtitles.Store(mContext).get(SERIES);

            assertEquals("sub-eng", stored.id); // the pick stays
            assertFalse(stored.hasSync()); // the answer is dropped
            assertFalse(logged("subtitle.sync.done"));

            for (File file : mFilmSubtitles) {
                assertFalse(file.getName(), file.getName().contains("sync"));
            }
        } finally {
            stopServer();
        }
    }

    /** A pick made before the job is what gets synced, so the answer still applies (the counter only drops picks made during the job) */
    @Test
    public void aPickBeforeTheSyncStillLetsTheAnswerApply() throws Exception {
        stub();
        syncRoutes(null, null, request -> "POST".equals(request.method)
                ? new TinyHttpServer.Response(200, "{\"state\":\"waiting\"}")
                : new TinyHttpServer.Response(200, DONE_SHIFT));
        new UtubotFilmSubtitles.Store(mContext).set(SERIES, new Choice(Choice.EXTERNAL, SUB, "tur", 0));
        playFilm();
        TestController controller = new TestController();

        try {
            openDialog(controller);
            controller.choose(mVideo, new Entry(Choice.EXTERNAL, SUB, "tur", "Turkish", false, false, null),
                    new UtubotFilmSubtitles.Store(mContext).get(SERIES));
            awaitFilmSubtitles(1); // the pick is applied
            mDialog.reset();
            openDialog(controller);
            button("Sync this subtitle").onSelect(true);
            awaitFilmSubtitles(2); // the synced copy is applied

            Choice stored = new UtubotFilmSubtitles.Store(mContext).get(SERIES);

            assertEquals(SUB, stored.id);
            assertEquals(2_400, stored.syncMs);
            assertEquals(1, stored.syncScale, 0.0);
            assertTrue(logged("subtitle.sync.done"));
        } finally {
            stopServer();
        }
    }

    /** A failure after the start (the network drops mid-job) is not reported as a start failure (the review's r1, finding 2) */
    @Test
    public void aPollFailureAfterTheStartIsNotReportedAsAStartFailure() throws Exception {
        stub();
        syncRoutes(null, null, request -> "POST".equals(request.method)
                ? new TinyHttpServer.Response(200, "{\"state\":\"waiting\"}")
                : new TinyHttpServer.Response(500, "{}"));
        new UtubotFilmSubtitles.Store(mContext).set(SERIES, new Choice(Choice.EXTERNAL, SUB, "tur", 0));
        playFilm();
        TestController controller = new TestController();

        try {
            openDialog(controller);
            button("Sync this subtitle").onSelect(true);
            awaitToast(mContext.getString(R.string.utubot_films_subtitles_sync_failed));

            Choice stored = new UtubotFilmSubtitles.Store(mContext).get(SERIES);

            assertEquals(0, stored.syncMs); // nothing changed
            assertTrue(mFilmSubtitles.isEmpty());
            assertTrue(logged("subtitle.sync.failed error after start"));
        } finally {
            stopServer();
        }
    }

    /** The stub's default sync answer is 404: an older server shows the unsupported line and changes nothing (the review's r1, finding 3) */
    @Test
    public void aServerWithoutTheSyncRouteShowsTheUnsupportedLine() throws Exception {
        stub(); // the default /sync answer is 404
        new UtubotFilmSubtitles.Store(mContext).set(SERIES, new Choice(Choice.EXTERNAL, SUB, "tur", 0));
        playFilm();
        TestController controller = new TestController();

        try {
            openDialog(controller);
            button("Sync this subtitle").onSelect(true);
            awaitToast(mContext.getString(R.string.utubot_films_subtitles_sync_unsupported));

            Choice stored = new UtubotFilmSubtitles.Store(mContext).get(SERIES);

            assertEquals(0, stored.syncMs); // nothing changed
            assertTrue(mFilmSubtitles.isEmpty());
            assertTrue(logged("subtitle.sync.failed error"));
        } finally {
            stopServer();
        }
    }

    /** The client's own give-up shows its line through the controller and changes nothing (the review's r1, finding 3) */
    @Test
    public void theGiveUpShowsItsLineThroughTheController() throws Exception {
        stub();
        syncRoutes(null, null, request -> new TinyHttpServer.Response(200, "{\"state\":\"waiting\"}"));
        new UtubotFilmSubtitles.Store(mContext).set(SERIES, new Choice(Choice.EXTERNAL, SUB, "tur", 0));
        playFilm();
        TestController controller = new TestController() {
            @Override
            long syncGiveUpMs() {
                return 0; // the job is given up on at once: the give-up branch of onSynced
            }
        };

        try {
            openDialog(controller);
            button("Sync this subtitle").onSelect(true);
            awaitToast(mContext.getString(R.string.utubot_films_subtitles_sync_gave_up));

            Choice stored = new UtubotFilmSubtitles.Store(mContext).get(SERIES);

            assertEquals(0, stored.syncMs); // nothing changed
            assertTrue(mFilmSubtitles.isEmpty());
            assertTrue(logged("subtitle.sync.failed timeout"));
        } finally {
            stopServer();
        }
    }

    /** The plain file is the one the next play of the release carries in its first source, with the sync riding on the choice */
    @Test
    public void thePlainFileIsCarriedByTheNextPlayWithTheSyncOnTheChoice() throws Exception {
        stub();
        syncRoutes(null, null, request -> "POST".equals(request.method)
                ? new TinyHttpServer.Response(200, "{\"state\":\"waiting\"}")
                : new TinyHttpServer.Response(200, DONE_SHIFT));
        new UtubotFilmSubtitles.Store(mContext).set(SERIES, new Choice(Choice.EXTERNAL, SUB, "tur", 0));
        playFilm();
        TestController controller = new TestController();

        try {
            openDialog(controller);
            button("Sync this subtitle").onSelect(true);
            awaitFilmSubtitles(1);
            Choice carried = UtubotFilmSubtitles.carriedChoice(mContext, mVideo.film, "tur");

            assertNotNull(carried);
            assertEquals(2_400, carried.syncMs);
            File plain = UtubotFilmSubtitles.file(mContext, mVideo.film.videoId(), carried);
            assertTrue(plain.isFile());
            assertEquals(UtubotFilmSubtitles.file(mContext, mVideo.film.videoId(), SUB), plain); // the plain file, not a copy
            assertFalse(plain.getName(), plain.getName().contains("sync"));
        } finally {
            stopServer();
        }
    }

    private void stub() throws Exception {
        mServer = new TinyHttpServer();
        mServer.on("/v1/films/subtitles", request -> {
            if (request.path.endsWith("/sync")) {
                return new TinyHttpServer.Response(404, "{}"); // replaced by mSyncHandler in the tests that press Sync
            }

            if (request.path.endsWith(".vtt")) {
                return new TinyHttpServer.Response(200, VTT);
            }

            return new TinyHttpServer.Response(200,
                    "{\"subtitles\":[{\"id\":\"" + SUB + "\",\"lang\":\"tur\",\"name\":\"Movie.Turkish.srt\",\"score\":0.9,\"best\":true}]}");
        });
        mServer.on("/v1/films/prefs/subtitles", request -> new TinyHttpServer.Response(200,
                "{\"default\":{\"on\":true,\"lang\":\"\",\"last\":null},\"titles\":{}}"));
        UtubotSettings.instance(mContext).setUrl("http://127.0.0.1:" + mServer.getPort());
        PlayerData.instance(mContext).setSubtitleLanguage("tur");
    }

    /**
     * The sync routes of the stub: TinyHttpServer matches by path prefix, so the /sync answer is folded into the one handler above
     * through this swap of the whole handler.
     */
    private void syncRoutes(@Nullable AtomicInteger starts, @Nullable AtomicInteger polls, TinyHttpServer.Handler sync) throws Exception {
        mServer.on("/v1/films/subtitles", request -> {
            if (request.path.endsWith("/sync")) {
                if ("POST".equals(request.method) && starts != null) {
                    starts.incrementAndGet();
                    assertTrue(request.body, request.body.contains("stream.mkv")); // the stream's address rides in the body
                    assertTrue(request.body, request.body.contains("duration_ms"));
                }

                if (polls != null) {
                    polls.incrementAndGet();
                }

                return sync.handle(request);
            }

            if (request.path.endsWith(".vtt")) {
                return new TinyHttpServer.Response(200, VTT);
            }

            return new TinyHttpServer.Response(200,
                    "{\"subtitles\":[{\"id\":\"" + SUB + "\",\"lang\":\"tur\",\"name\":\"Movie.Turkish.srt\",\"score\":0.9,\"best\":true}]}");
        });
    }

    private void stopServer() {
        if (mServer != null) {
            mServer.stop();
            mServer = null;
        }
    }

    private void playFilm() {
        mFilmSubtitles.clear();
        mTimings.clear();
        mPlayerCalls.clear();
        mVideo.film = new UtubotFilmPlay(SERIES, UtubotRealDebridClient.TYPE_SERIES, SERIES, "A film", null, 0, 0,
                "https://utubot.example.com/stream.mkv", "720p.mkv", 0, 0);
    }

    /** Opens the dialog through the menu entry and waits until it was shown */
    private void openDialog() throws Exception {
        openDialog(new TestController());
    }

    private void openDialog(TestController controller) throws Exception {
        controller.openFromMenu(mVideo);
        long deadline = System.currentTimeMillis() + 10_000;

        while (!mDialog.shown && System.currentTimeMillis() < deadline) {
            shadowOf(Looper.getMainLooper()).idle();
            Thread.sleep(10);
        }

        assertTrue("The dialog was not shown", mDialog.shown);
    }

    /** The single button of the dialog whose title starts with this, or null */
    @Nullable
    private OptionItem button(String titleStart) {
        for (OptionCategory category : mDialog.categories) {
            if (category.type != OptionCategory.TYPE_SINGLE_BUTTON) {
                continue;
            }

            for (OptionItem item : category.options) {
                if (item.getTitle().toString().startsWith(titleStart)) {
                    return item;
                }
            }
        }

        return null;
    }

    @Nullable
    private OptionCategory category(int titleRes) {
        String title = mContext.getString(titleRes);

        for (OptionCategory category : mDialog.categories) {
            if (category.title != null && title.contentEquals(category.title)) {
                return category;
            }
        }

        return null;
    }

    private void awaitFilmSubtitles(int count) throws InterruptedException {
        long deadline = System.currentTimeMillis() + 15_000;

        while (mFilmSubtitles.size() < count && System.currentTimeMillis() < deadline) {
            shadowOf(Looper.getMainLooper()).idle();
            Thread.sleep(10);
        }

        assertTrue("The player never got the subtitle", mFilmSubtitles.size() >= count);
    }

    /** Waits until the sync job was asked this many times (the POST counts as one) */
    private void awaitPolls(AtomicInteger polls, int count) throws InterruptedException {
        long deadline = System.currentTimeMillis() + 15_000;

        while (polls.get() < count && System.currentTimeMillis() < deadline) {
            shadowOf(Looper.getMainLooper()).idle();
            Thread.sleep(10);
        }

        assertTrue("The sync job was not asked often enough", polls.get() >= count);
    }

    /** Idles the main looper for a moment, so an answer that was posted runs before an assertion on its absence */
    private void settle() throws InterruptedException {
        long deadline = System.currentTimeMillis() + 2_000;

        while (System.currentTimeMillis() < deadline) {
            shadowOf(Looper.getMainLooper()).idle();
            Thread.sleep(25);
        }
    }

    /** Waits until the latest toast is exactly this text (the "Syncing..." line comes first and must not be mistaken for it) */
    private void awaitToast(String expected) throws InterruptedException {
        long deadline = System.currentTimeMillis() + 15_000;

        while (!expected.equals(ShadowToast.getTextOfLatestToast()) && System.currentTimeMillis() < deadline) {
            shadowOf(Looper.getMainLooper()).idle();
            Thread.sleep(10);
        }

        assertEquals(expected, ShadowToast.getTextOfLatestToast());
    }

    private boolean logged(String prefix) {
        for (String line : UtubotPlayerLog.tail(64)) {
            if (line.contains(" " + prefix + " ") || line.endsWith(" " + prefix)) {
                return true;
            }
        }

        return false;
    }

    private PlaybackView player() {
        return (PlaybackView) Proxy.newProxyInstance(PlaybackView.class.getClassLoader(), new Class<?>[]{PlaybackView.class},
                (proxy, method, args) -> {
                    mPlayerCalls.add(method.getName());

                    switch (method.getName()) {
                        case "getSubtitleFormats":
                            return mTracks;
                        case "setFilmSubtitle":
                            mFilmSubtitles.add((File) args[0]);
                            return null;
                        case "setFilmSubtitleTiming":
                            mTimings.add(new double[]{(Long) args[0], (Double) args[1]});
                            return null;
                        case "getDurationMs":
                            return 600_000L;
                        default:
                            break;
                    }

                    Class<?> type = method.getReturnType();

                    if (type == boolean.class) {
                        return false;
                    } else if (type == int.class) {
                        return 0;
                    } else if (type == long.class) {
                        return 0L;
                    } else if (type == float.class) {
                        return 0f;
                    } else if (type == double.class) {
                        return 0d;
                    }

                    return null;
                });
    }

    private class TestController extends UtubotFilmSubtitlesController {
        TestController() {
            setAltContext(mContext);
        }

        @Override
        public PlaybackView getPlayer() {
            return mPlayer;
        }

        @Override
        public Video getVideo() {
            return mVideo;
        }
    }

    private static final class TestDialog extends AppDialogPresenter {
        final List<OptionCategory> categories = new ArrayList<>();
        boolean shown;
        OptionItem focused;

        TestDialog(Context context) {
            super(context);
        }

        void reset() {
            categories.clear();
            shown = false;
        }

        @Override
        public void appendRadioCategory(CharSequence categoryTitle, List<OptionItem> items) {
            categories.add(OptionCategory.radioList(categoryTitle, items));
        }

        @Override
        public void appendSingleButton(OptionItem optionItem) {
            categories.add(OptionCategory.singleButton(optionItem));
        }

        @Override
        public void showDialog(CharSequence dialogTitle, Runnable onFinish) {
            shown = true;
        }

        @Override
        public void setFocusedItem(OptionItem item) {
            focused = item;
        }

        @Override
        public void setId(int id) {
        }

        @Override
        public void setOnFinish(Runnable onFinish) {
        }

        @Override
        public void enableTransparent(boolean enable) {
        }

        @Override
        public void enableExpandable(boolean enable) {
        }

        @Override
        public boolean isDialogShown() {
            return shown;
        }
    }

    private static Object getStatic(Class<?> type, String name) throws Exception {
        Field field = type.getDeclaredField(name);
        field.setAccessible(true);

        return field.get(null);
    }

    private static void setStatic(Class<?> type, String name, Object value) throws Exception {
        Field field = type.getDeclaredField(name);
        field.setAccessible(true);
        field.set(null, value);
    }
}