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
import com.liskovsoft.smartyoutubetv2.common.exoplayer.versions.renderer.CustomOverridesRenderersFactory;
import com.liskovsoft.smartyoutubetv2.common.exoplayer.versions.selector.RestoreTrackSelector;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotCaptions;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmPlay;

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
 * adb shell am start -n dev.utubot.tv/com.liskovsoft.smartyoutubetv2.tv.utubot.harness.FilmSubtitleHarnessActivity \
 *     --es url file:///data/data/dev.utubot.tv/files/film.mkv \
 *     --es subs "en=/data/data/dev.utubot.tv/files/en.vtt,fr=/data/data/dev.utubot.tv/files/fr.vtt"
 * </pre>
 *
 * The script: an internet subtitle, another one, the first again, one of the file's own tracks, off.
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

    private void buildScript() {
        add("open", () -> { });

        if (mSubs.size() >= 2) {
            add("internet " + mSubs.get(0)[0], () -> applyExternal(0));
            add("internet " + mSubs.get(1)[0], () -> applyExternal(1));
            add("internet " + mSubs.get(0)[0] + " again", () -> applyExternal(0));
        }

        add("file track", () -> {
            mController.setFilmSubtitle(null, "", "", "");
            FormatItem track = firstFileTrack();

            if (track != null) {
                mController.selectFormat(track);
            }
        });
        add("off", () -> {
            mController.setFilmSubtitle(null, "", "", "");
            mController.selectFormat(FormatItem.SUBTITLE_NONE);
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

    private FormatItem firstFileTrack() {
        List<FormatItem> formats = mController.getSubtitleFormats();

        for (FormatItem format : formats == null ? new ArrayList<FormatItem>() : formats) {
            if (!format.isDefault() && format.getFormatId() != null && !format.getFormatId().startsWith(UtubotCaptions.TRACK_ID_PREFIX)) {
                return format;
            }
        }

        return null;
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
            Log.i(TAG, "script done");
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
            Log.i(TAG, "step " + name + " took " + (SystemClock.uptimeMillis() - started) + " ms");
            mHandler.postDelayed(this::nextStep, 500);
            return;
        }

        mHandler.postDelayed(() -> waitResume(name, positionAtSwitch, started), 50);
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
                    Log.i(TAG, "event " + method.getName());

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