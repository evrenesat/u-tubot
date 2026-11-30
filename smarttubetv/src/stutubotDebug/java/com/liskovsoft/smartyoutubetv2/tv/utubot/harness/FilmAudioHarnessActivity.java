package com.liskovsoft.smartyoutubetv2.tv.utubot.harness;

import android.app.Activity;
import android.graphics.Color;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.util.Log;
import android.view.Gravity;
import android.view.KeyEvent;
import android.view.ViewGroup;
import android.widget.FrameLayout;
import android.widget.TextView;

import com.google.android.exoplayer2.Format;
import com.google.android.exoplayer2.SimpleExoPlayer;
import com.google.android.exoplayer2.trackselection.AdaptiveTrackSelection;
import com.google.android.exoplayer2.trackselection.DefaultTrackSelector;
import com.google.android.exoplayer2.ui.PlayerView;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.listener.PlayerEventListener;
import com.liskovsoft.smartyoutubetv2.common.exoplayer.controller.ExoPlayerController;
import com.liskovsoft.smartyoutubetv2.common.exoplayer.other.ExoPlayerInitializer;
import com.liskovsoft.smartyoutubetv2.common.exoplayer.selector.FormatItem;
import com.liskovsoft.smartyoutubetv2.common.exoplayer.versions.renderer.CustomOverridesRenderersFactory;
import com.liskovsoft.smartyoutubetv2.common.exoplayer.versions.selector.RestoreTrackSelector;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmAudioChoice;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmPlay;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotPlayerLog;

import java.lang.reflect.Proxy;
import java.util.Collections;
import java.util.List;

/**
 * Debug builds only. Plays a film file (an MKV with several audio tracks, see {@code scripts/make_film_audio_fixtures.sh}) as a film of
 * the app: the real {@link ExoPlayerController}, the real track selector and the per-title audio memory. The status shows the audio
 * format the player really decodes and the picker's rows; Up and Down move through the rows, Center picks one the way the player's
 * audio list does (the pick is remembered for the title). Every status line goes to the log (tag {@link #TAG}).
 *
 * <pre>
 * adb shell am start -n dev.utubot.tv/com.liskovsoft.smartyoutubetv2.tv.utubot.harness.FilmAudioHarnessActivity \
 *     --es progress_id tt0000001 --es url file:///data/data/dev.utubot.tv/files/main_then_commentary.mkv
 * </pre>
 */
public class FilmAudioHarnessActivity extends Activity {
    private static final String TAG = "UtubotFilmAudioHarness";
    private static final String EXTRA_PROGRESS_ID = "progress_id";
    private static final String EXTRA_URL = "url";
    private static final int STATUS_INTERVAL_MS = 500;
    private static final int STATUS_TEXT_SIZE_SP = 18;
    private static final int STATUS_PADDING_PX = 24;
    private static final int STATUS_BACKGROUND = 0xAA000000;
    private static final int LOG_TAIL_LINES = 60;
    private final Handler mHandler = new Handler(Looper.getMainLooper());
    private final Runnable mShowStatus = this::showStatus;
    private ExoPlayerInitializer mInitializer;
    private ExoPlayerController mController;
    private SimpleExoPlayer mPlayer;
    private TextView mStatus;
    private String mLastStatus = "";
    private String mLastLogged = "";
    private Video mVideo;
    private int mCursor;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);

        String progressId = getIntent().getStringExtra(EXTRA_PROGRESS_ID);
        String url = getIntent().getStringExtra(EXTRA_URL);

        if (progressId == null || url == null) {
            finish();
            return;
        }

        FrameLayout root = new FrameLayout(this);
        root.setBackgroundColor(Color.BLACK);
        PlayerView playerView = new PlayerView(this);
        playerView.setUseController(false);
        root.addView(playerView, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        mStatus = new TextView(this);
        mStatus.setTextColor(Color.WHITE);
        mStatus.setBackgroundColor(STATUS_BACKGROUND);
        mStatus.setTextSize(STATUS_TEXT_SIZE_SP);
        mStatus.setPadding(STATUS_PADDING_PX, STATUS_PADDING_PX, STATUS_PADDING_PX, STATUS_PADDING_PX);
        root.addView(mStatus, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT,
                Gravity.TOP | Gravity.START));
        setContentView(root);

        mInitializer = new ExoPlayerInitializer(this);
        mController = new ExoPlayerController(this, noOpListener());
        DefaultTrackSelector trackSelector = new RestoreTrackSelector(new AdaptiveTrackSelection.Factory());
        mController.setTrackSelector(trackSelector);
        mPlayer = mInitializer.createPlayer(this, new CustomOverridesRenderersFactory(this), trackSelector);
        mPlayer.setPlayWhenReady(true);
        mController.setPlayer(mPlayer);
        playerView.setPlayer(mPlayer);

        mVideo = Video.fromFilm(new UtubotFilmPlay(progressId, "movie", progressId, "Audio track harness", null, 0, 0, url, "harness", 0, 0));
        mController.setVideo(mVideo);
        mController.openUrlList(Collections.singletonList(url));
        mHandler.post(mShowStatus);
    }

    @Override
    protected void onDestroy() {
        mHandler.removeCallbacks(mShowStatus);

        if (mController != null) {
            mController.release();
        }

        if (mInitializer != null) {
            mInitializer.release();
        }

        super.onDestroy();
    }

    @Override
    public boolean onKeyDown(int keyCode, KeyEvent event) {
        if (mController == null) {
            return super.onKeyDown(keyCode, event);
        }

        List<FormatItem> rows = mController.getAudioFormats();

        if (rows != null && !rows.isEmpty()) {
            if (keyCode == KeyEvent.KEYCODE_DPAD_DOWN) {
                mCursor = Math.min(rows.size() - 1, mCursor + 1);
                return true;
            }

            if (keyCode == KeyEvent.KEYCODE_DPAD_UP) {
                mCursor = Math.max(0, mCursor - 1);
                return true;
            }

            if (keyCode == KeyEvent.KEYCODE_DPAD_CENTER || keyCode == KeyEvent.KEYCODE_ENTER) {
                FormatItem row = rows.get(Math.min(mCursor, rows.size() - 1));
                // What the audio list of the player does when a row is picked
                mController.selectFormat(row);
                UtubotFilmAudioChoice.remember(this, mVideo, row);
                log("picked " + row.getTitle());
                return true;
            }
        }

        return super.onKeyDown(keyCode, event);
    }

    private void showStatus() {
        StringBuilder text = new StringBuilder();
        Format playing = mPlayer.getAudioFormat();
        text.append("decoding audio: ").append(playing == null ? "none" : describe(playing));

        List<FormatItem> rows = mController.getAudioFormats();

        if (rows != null) {
            for (int i = 0; i < rows.size(); i++) {
                FormatItem row = rows.get(i);
                text.append('\n').append(i == mCursor ? "> " : "  ").append(row.isSelected() ? "(x) " : "( ) ").append(row.getTitle());
            }
        }

        String shown = text.toString();

        if (!shown.equals(mLastStatus)) {
            mLastStatus = shown;
            mStatus.setText(shown);
            log(shown.replace("\n", " | "));
        }

        logPlayerLog();
        mHandler.postDelayed(mShowStatus, STATUS_INTERVAL_MS);
    }

    /** The audio events of the app's player log, as the next report would carry them */
    private void logPlayerLog() {
        StringBuilder lines = new StringBuilder();

        for (String line : UtubotPlayerLog.tail(LOG_TAIL_LINES)) {
            if (line.contains("player.audio.track") || line.contains("player.track.selected")) {
                lines.append(line).append('\n');
            }
        }

        String text = lines.toString();

        if (!text.equals(mLastLogged)) {
            mLastLogged = text;
            Log.i(TAG, "player log:\n" + text);
        }
    }

    private static String describe(Format format) {
        return "id=" + format.id + " title=\"" + format.label + "\" ch=" + format.channelCount + " " + format.sampleMimeType;
    }

    private static void log(String message) {
        Log.i(TAG, message);
    }

    private static PlayerEventListener noOpListener() {
        return (PlayerEventListener) Proxy.newProxyInstance(PlayerEventListener.class.getClassLoader(),
                new Class<?>[]{PlayerEventListener.class},
                (proxy, method, args) -> {
                    Class<?> type = method.getReturnType();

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
