package com.liskovsoft.smartyoutubetv2.tv.utubot.harness;

import android.app.Activity;
import android.graphics.Color;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.util.Log;
import android.view.ViewGroup;
import android.widget.FrameLayout;
import android.widget.TextView;

import androidx.annotation.Nullable;

import com.google.android.exoplayer2.SimpleExoPlayer;
import com.google.android.exoplayer2.trackselection.AdaptiveTrackSelection;
import com.google.android.exoplayer2.trackselection.DefaultTrackSelector;
import com.google.android.exoplayer2.ui.PlayerView;
import com.google.android.exoplayer2.ui.SubtitleView;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.listener.PlayerEventListener;
import com.liskovsoft.smartyoutubetv2.common.exoplayer.controller.ExoPlayerController;
import com.liskovsoft.smartyoutubetv2.common.exoplayer.other.ExoPlayerInitializer;
import com.liskovsoft.smartyoutubetv2.common.exoplayer.other.SubtitleManager;
import com.liskovsoft.smartyoutubetv2.common.exoplayer.selector.FormatItem;
import com.liskovsoft.smartyoutubetv2.common.exoplayer.selector.TrackSelectorUtil;
import com.liskovsoft.smartyoutubetv2.common.exoplayer.versions.renderer.CustomOverridesRenderersFactory;
import com.liskovsoft.smartyoutubetv2.common.exoplayer.versions.selector.RestoreTrackSelector;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotCaptions;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmPlay;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmSubtitles;

import java.io.File;
import java.lang.reflect.Proxy;
import java.util.ArrayList;
import java.util.List;

/**
 * Debug builds only. Opens a local file as a film through the real {@link ExoPlayerController} (the film path, a progressive source) and
 * applies a script of subtitle switches, so the stall of a switch can be measured on an emulator without a backend (UTB-1247): every
 * step logs how long the player took to move on after it, and the position is logged throughout, so a switch that opens the source
 * again shows as a gap.
 *
 * <pre>
 * scripts/make_film_subtitle_fixtures.sh temp/subtitles 180
 * adb push temp/subtitles/film_two_subtitles.mkv /data/local/tmp/
 * adb shell run-as dev.utubot.tv cp /data/local/tmp/film_two_subtitles.mkv files/
 * adb shell run-as dev.utubot.tv sh -c 'cat &gt; files/en.vtt' &lt; temp/subtitles/en.vtt      (and fr.vtt)
 * adb shell am start -n dev.utubot.tv/com.liskovsoft.smartyoutubetv2.tv.utubot.harness.FilmSubtitleHarnessActivity \
 *     --es url file:///data/data/dev.utubot.tv/files/film_two_subtitles.mkv \
 *     --es subs "en=/data/data/dev.utubot.tv/files/en.vtt,fr=/data/data/dev.utubot.tv/files/fr.vtt"
 * adb logcat -d -s FilmSubtitleHarness
 * </pre>
 *
 * The script is the picker's own, in the order the picker uses it: an internet subtitle, another one, the first again, a track of the
 * file, the other one of the file, the first internet subtitle again, off. A step that opens the source again leaves a gap where the
 * position stands still; a step that only selects a track does not.
 */
public class FilmSubtitleHarnessActivity extends Activity {
    private static final String TAG = "FilmSubtitleHarness";
    private static final String EXTRA_URL = "url";
    private static final String EXTRA_SUBS = "subs";
    private static final int TRACK_WAIT_MS = 20_000;
    private static final int RESUME_LIMIT_MS = 15_000;
    /** The position has to move this far past the one of the switch for the player to be back on its way */
    private static final int RESUME_ADVANCE_MS = 300;
    private static final int TICK_MS = 200;
    private final Handler mHandler = new Handler(Looper.getMainLooper());
    private final List<String[]> mSubs = new ArrayList<>();
    private final List<String> mStepNames = new ArrayList<>();
    private final List<String> mStepResults = new ArrayList<>();
    private final List<Runnable> mSteps = new ArrayList<>();
    private int mStep = -1;
    private ExoPlayerInitializer mInitializer;
    private ExoPlayerController mController;
    private TextView mStatus;
    private Video mVideo;
    private String mUrl = "";

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);

        String url = getIntent().getStringExtra(EXTRA_URL);

        if (url == null) {
            finish();
            return;
        }

        mUrl = url;

        String subs = getIntent().getStringExtra(EXTRA_SUBS);

        for (String entry : subs == null ? new String[0] : subs.split(",")) {
            String[] parts = entry.split("=", 2);

            if (parts.length == 2) {
                mSubs.add(parts);
            }
        }

        FrameLayout root = new FrameLayout(this);
        root.setBackgroundColor(Color.BLACK);
        PlayerView playerView = new PlayerView(this);
        playerView.setUseController(false);
        root.addView(playerView, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        SubtitleView subtitleView = new SubtitleView(this);
        root.addView(subtitleView, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        mStatus = new TextView(this);
        mStatus.setTextColor(Color.WHITE);
        mStatus.setTextSize(16);
        root.addView(mStatus, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        setContentView(root);

        mInitializer = new ExoPlayerInitializer(this);
        mController = new ExoPlayerController(this, loggingListener());
        DefaultTrackSelector trackSelector = new RestoreTrackSelector(new AdaptiveTrackSelection.Factory());
        mController.setTrackSelector(trackSelector);
        SimpleExoPlayer player = mInitializer.createPlayer(this, new CustomOverridesRenderersFactory(this), trackSelector);
        player.setPlayWhenReady(true);
        mController.setPlayer(player);
        playerView.setPlayer(player);
        SubtitleManager subtitleManager = new SubtitleManager(subtitleView);
        player.getTextComponent().addTextOutput(subtitleManager);
        subtitleManager.show(true);

        mVideo = Video.fromFilm(new UtubotFilmPlay("harnessFilm", "movie", "harnessFilm", "Subtitle switch check", null, 0, 0, mUrl,
                "harness", 0, 0));
        mController.setVideo(mVideo);
        mController.openProgressiveUrl(mUrl);
        mHandler.post(this::tick);
        mHandler.postDelayed(this::buildScript, 1_000);
    }

    @Override
    protected void onDestroy() {
        mHandler.removeCallbacksAndMessages(null);

        if (mController != null) {
            mController.release();
        }

        if (mInitializer != null) {
            mInitializer.release();
        }

        super.onDestroy();
    }

    /** The picker's script, in the order the picker uses it (see the class comment) */
    private void buildScript() {
        add("open", () -> { });

        if (mSubs.size() >= 2) {
            add("internet " + mSubs.get(0)[0], () -> applyExternal(0));
            add("internet " + mSubs.get(1)[0], () -> applyExternal(1));
            add("internet " + mSubs.get(0)[0] + " again", () -> applyExternal(0));
        }

        add("file track 1", () -> selectFileTrack(0));
        add("file track 2", () -> selectFileTrack(1));

        if (mSubs.size() >= 1) {
            add("internet " + mSubs.get(0)[0] + " once more", () -> applyExternal(0));
        }

        add("off", () -> {
            mController.selectFormat(FormatItem.SUBTITLE_NONE);
            mController.setFilmSubtitle(null, "", "", "");
        });

        waitTracks(0);
    }

    private void add(String name, Runnable action) {
        mStepNames.add(name);
        mSteps.add(action);
    }

    private void applyExternal(int index) {
        String[] sub = mSubs.get(index);
        mController.setFilmSubtitle(new File(sub[1]), sub[0], sub[0], sub[0]);
    }

    /** A track of the file: selected first, as the picker does, so the words change before the pick of the title is dropped */
    private void selectFileTrack(int index) {
        FormatItem track = fileTrack(index);

        if (track != null) {
            mController.selectFormat(track);
        } else {
            Log.w(TAG, "no track of the file at " + index);
        }

        mController.setFilmSubtitle(null, "", "", "");
    }

    /** A track of the file as the picker lists it: not a subtitle from the internet and not an HQ caption track */
    @Nullable
    private FormatItem fileTrack(int index) {
        List<FormatItem> found = new ArrayList<>();
        List<FormatItem> formats = mController.getSubtitleFormats();

        for (FormatItem format : formats == null ? new ArrayList<FormatItem>() : formats) {
            String id = format.getFormatId();

            if (!format.isDefault() && id != null && !id.startsWith(UtubotCaptions.TRACK_ID_PREFIX)
                    && !id.startsWith(UtubotFilmSubtitles.TRACK_PREFIX)) {
                found.add(format);
            }
        }

        FormatItem track = index < found.size() ? found.get(index) : null;

        if (track != null) {
            Log.i(TAG, "file track " + index + " is " + track.getFormatId() + " " + track.getTitle());
        }

        return track;
    }

    private void waitTracks(int waitedMs) {
        List<FormatItem> formats = mController.getSubtitleFormats();

        if (formats != null && !formats.isEmpty()) {
            Log.i(TAG, "tracks after " + waitedMs + " ms: " + formats.size());
            nextStep();
            return;
        }

        if (waitedMs >= TRACK_WAIT_MS) {
            Log.e(TAG, "no subtitle tracks after " + waitedMs + " ms");
            return;
        }

        mHandler.postDelayed(() -> waitTracks(waitedMs + 500), 500);
    }

    /** The switch, then the time until the position moved on: a step that opens the source again leaves a gap here */
    private void nextStep() {
        mStep++;

        if (mStep >= mSteps.size()) {
            summary();
            return;
        }

        String name = mStepNames.get(mStep);
        long positionAtSwitch = mController.getPositionMs();
        long started = SystemClock.uptimeMillis();
        mSteps.get(mStep).run();
        Log.i(TAG, "step " + name + " at position " + positionAtSwitch);
        waitResume(name, positionAtSwitch, started);
    }

    private void waitResume(String name, long positionAtSwitch, long started) {
        long position = mController.getPositionMs();

        if (position >= positionAtSwitch + RESUME_ADVANCE_MS || SystemClock.uptimeMillis() - started > RESUME_LIMIT_MS) {
            long took = SystemClock.uptimeMillis() - started;
            FormatItem selected = mController.getSubtitleFormat();
            String picked = selected == null ? "none" : String.valueOf(selected.getTitle());
            mStepResults.add(name + "=" + took + " ms");
            Log.i(TAG, "step " + name + " took " + took + " ms, subtitle now " + picked);
            mHandler.postDelayed(this::nextStep, 500);
            return;
        }

        mHandler.postDelayed(() -> waitResume(name, positionAtSwitch, started), 50);
    }

    /** One line with every switch time, for the report */
    private void summary() {
        StringBuilder summary = new StringBuilder();

        for (String result : mStepResults) {
            summary.append(summary.length() == 0 ? "" : " ").append(result);
        }

        Log.i(TAG, "summary " + summary);
    }

    private void tick() {
        mStatus.setText("position " + mController.getPositionMs() / 1000 + " s");
        mHandler.postDelayed(this::tick, TICK_MS);
    }

    /** Every event of the player: a switch that opens the source again shows as a buffering gap */
    private PlayerEventListener loggingListener() {
        return (PlayerEventListener) Proxy.newProxyInstance(PlayerEventListener.class.getClassLoader(),
                new Class<?>[]{PlayerEventListener.class}, (proxy, method, args) -> {
                    Class<?> type = method.getReturnType();
                    Log.i(TAG, "event " + (args != null && args.length == 2 && "onPlayerStateChanged".equals(method.getName())
                            ? "state " + TrackSelectorUtil.stateToString((Integer) args[1]) : method.getName()));

                    if (type == boolean.class) {
                        return false;
                    } else if (type == int.class) {
                        return 0;
                    } else if (type == long.class) {
                        return 0L;
                    }

                    return null;
                });
    }
}