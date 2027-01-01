package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.app.Activity;
import android.app.Dialog;
import android.content.Context;
import android.content.ContextWrapper;
import android.content.Intent;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.StateListDrawable;
import android.graphics.Typeface;
import android.util.DisplayMetrics;
import android.view.Gravity;
import android.view.KeyEvent;
import android.view.View;
import android.view.ViewGroup;
import android.view.Window;
import android.widget.Button;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.TextView;

import androidx.annotation.Nullable;

import com.liskovsoft.smartyoutubetv2.common.R;

/**
 * "Describe by voice…" over the playing video: a mic the owner taps to record, the transcript the
 * backend returns in an editable box, and "Use this" to build the cut with it. The video is not
 * touched and keeps playing; Back takes the sheet away. The microphone is released when the sheet
 * leaves the window or its window is hidden (Home, another app).
 */
public final class UtubotCutSpeechView extends FrameLayout {
    public interface OnDescriptionReady {
        void onDescription(String text);
    }

    private enum State {
        RECORDING, TRANSCRIBING, TRANSCRIPT, ERROR
    }

    private static final int PULSE_HZ = 3;
    private static final int SCRIM = 0xD0000000;
    private static final int TEXT = 0xFFFFFFFF;
    private static final int MUTED = 0xB3FFFFFF;
    private static final int TITLE_SP = 20;
    private static final int BODY_SP = 16;
    private static final int PADDING = 48;
    private static final int MS_PER_SECOND = 1000;
    private static final int SECONDS_PER_MINUTE = 60;
    private static final int METER_HEIGHT = 16;
    private static final int METER_WIDTH = 600;
    private static final int METER_TRACK = 0x33FFFFFF;
    private static final int ACCENT = 0xFFC8F23A;
    private static final int FOCUS_RING = 0xFFFFFFFF;
    private static final int FOCUS_RING_WIDTH = 6;
    private static final float METER_FULL_RMS = 4000f;

    final UtubotSpeechInput mSpeech;
    private final OnDescriptionReady mOnReady;
    private final Activity mActivity;
    private final LinearLayout mColumn;
    private final TextView mTitle;
    private final TextView mStatus;
    private final EditText mTranscript;
    private final Button mPrimary;
    private final Button mSecondary;
    private final Button mTertiary;
    private final LevelMeter mMeter;
    private final TextView mTime;
    @Nullable private Dialog mDialog;

    private final String mLanguageHint;
    private final int mMaxSeconds;
    private final UtubotSpeechInput.Listener mDescribeListener;

    private State mState = State.RECORDING;
    private String mError = "";
    private boolean mErrorInTranscript;
    private boolean mAdding;
    private boolean mActive = true;
    private final Runnable mPulse = new Runnable() {
        private boolean on = true;

        @Override
        public void run() {
            if (mState != State.RECORDING) {
                return;
            }
            mStatus.setTextColor(on ? Color.WHITE : 0x60FFFFFF);
            on = !on;
            postDelayed(this, 1000 / PULSE_HZ);
        }
    };

    UtubotCutSpeechView(Activity activity, UtubotClient client, OnDescriptionReady onReady,
                                @Nullable String languageHint, int maxSeconds) {
        super(activity);
        mActivity = activity;
        mOnReady = onReady;
        mLanguageHint = languageHint;
        mMaxSeconds = maxSeconds;
        setBackgroundColor(SCRIM);
        setFocusable(false);
        setDescendantFocusability(FOCUS_AFTER_DESCENDANTS);

        mColumn = new LinearLayout(activity);
        mColumn.setOrientation(LinearLayout.VERTICAL);
        mColumn.setGravity(Gravity.CENTER_HORIZONTAL);
        mColumn.setPadding(PADDING, PADDING, PADDING, PADDING);
        addView(mColumn, new LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT, Gravity.CENTER));

        mTitle = new TextView(activity);
        mTitle.setTextColor(TEXT);
        mTitle.setTextSize(TITLE_SP);
        mTitle.setTypeface(Typeface.DEFAULT_BOLD);
        mTitle.setGravity(Gravity.CENTER);
        mColumn.addView(mTitle, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT));

        mStatus = new TextView(activity);
        mStatus.setTextColor(MUTED);
        mStatus.setTextSize(BODY_SP);
        mStatus.setGravity(Gravity.CENTER);
        mColumn.addView(mStatus, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        LinearLayout.LayoutParams statusParams = (LinearLayout.LayoutParams) mStatus.getLayoutParams();
        statusParams.topMargin = 12;

        mMeter = new LevelMeter(activity);
        LinearLayout.LayoutParams meterParams = new LinearLayout.LayoutParams(METER_WIDTH, METER_HEIGHT);
        meterParams.topMargin = 16;
        mColumn.addView(mMeter, meterParams);

        mTime = new TextView(activity);
        mTime.setTextColor(MUTED);
        mTime.setTextSize(BODY_SP);
        mTime.setGravity(Gravity.CENTER);
        mColumn.addView(mTime, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT));

        mTranscript = new EditText(activity);
        mTranscript.setBackgroundColor(0x33FFFFFF);
        mTranscript.setTextColor(TEXT);
        mTranscript.setTypeface(Typeface.DEFAULT);
        mTranscript.setTextSize(BODY_SP);
        mTranscript.setHint(R.string.utubot_speech_edit);
        mTranscript.setMaxLines(6);
        mTranscript.setGravity(Gravity.TOP | Gravity.START);
        mTranscript.setPadding(16, 16, 16, 16);
        mTranscript.setVisibility(View.GONE);
        mColumn.addView(mTranscript, new LinearLayout.LayoutParams(
                Math.min(screenPx(activity) * 3 / 4, 900), LinearLayout.LayoutParams.WRAP_CONTENT));

        mTranscript.setId(View.generateViewId());
        mPrimary = actionButton(R.string.utubot_speech_record, view -> onPrimary());
        mSecondary = actionButton(R.string.utubot_speech_record_again, view -> onSecondary());
        mTertiary = actionButton(R.string.utubot_speech_start_over, view -> onTertiary());
        mSecondary.setVisibility(View.GONE);
        mTertiary.setVisibility(View.GONE);
        mColumn.addView(mPrimary, new LinearLayout.LayoutParams(LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT));
        mColumn.addView(mSecondary, new LinearLayout.LayoutParams(LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT));
        mColumn.addView(mTertiary, new LinearLayout.LayoutParams(LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT));

        mTertiary.setId(View.generateViewId());
        mSecondary.setId(View.generateViewId());
        mPrimary.setId(View.generateViewId());
        mTranscript.setNextFocusDownId(mPrimary.getId());
        mPrimary.setNextFocusUpId(mTranscript.getId());
        mPrimary.setNextFocusDownId(mSecondary.getId());
        mSecondary.setNextFocusUpId(mPrimary.getId());
        mSecondary.setNextFocusDownId(mTertiary.getId());
        mTertiary.setNextFocusUpId(mSecondary.getId());

        mDescribeListener = new UtubotSpeechInput.Listener() {
            @Override
            public void onProgress(String message) {
                // The capture reports progress once it is listening; the sheet already shows it.

            }

            @Override
            public void onLevel(float rms, int elapsedMs) {
                post(() -> showLevel(rms, elapsedMs));
            }

            @Override
            public void onText(String text) {
                post(() -> {
                    String combined = text;
                    if (mAdding) {
                        String existing = mTranscript.getText().toString().trim();
                        if (!existing.isEmpty()) {
                            combined = existing + " " + text;
                        }
                    }
                    mAdding = false;
                    mErrorInTranscript = false;
                    mTranscript.setText(combined);
                    mTranscript.setSelection(combined.length());
                    setState(State.TRANSCRIPT);
                });
            }

            @Override
            public void onError(String message) {
                post(() -> showError(message));
            }
        };

        mSpeech = new UtubotSpeechInput(activity, client);
        mSpeech.describe(languageHint, maxSeconds, UtubotSilenceGate.DESCRIBE_END_SILENCE_MS, mDescribeListener);
        draw();
    }

    private Button actionButton(int labelRes, View.OnClickListener click) {
        Button button = new Button(mActivity);
        button.setTextColor(Color.BLACK);
        button.setBackground(focusableBackground());
        button.setFocusable(true);
        button.setFocusableInTouchMode(true);
        button.setPadding(48, 16, 48, 16);
        button.setTextSize(BODY_SP);
        button.setOnClickListener(click);
        return button;
    }

    private static StateListDrawable focusableBackground() {
        GradientDrawable idle = new GradientDrawable();
        idle.setColor(ACCENT);
        GradientDrawable focused = new GradientDrawable();
        focused.setColor(ACCENT);
        focused.setStroke(FOCUS_RING_WIDTH, FOCUS_RING);
        StateListDrawable states = new StateListDrawable();
        states.addState(new int[]{android.R.attr.state_focused}, focused);
        states.addState(new int[0], idle);
        return states;
    }

    /** A bar that follows the loudness of what the microphone hears. */
    private static final class LevelMeter extends View {
        private final Paint mPaint = new Paint();
        private float mLevel;

        LevelMeter(Context context) {
            super(context);
        }

        void setLevel(float level) {
            mLevel = level;
            invalidate();
        }

        @Override
        protected void onDraw(Canvas canvas) {
            mPaint.setColor(METER_TRACK);
            canvas.drawRect(0, 0, getWidth(), getHeight(), mPaint);
            mPaint.setColor(ACCENT);
            canvas.drawRect(0, 0, getWidth() * mLevel, getHeight(), mPaint);
        }
    }

    private static int screenPx(Context context) {
        DisplayMetrics metrics = context.getResources().getDisplayMetrics();
        return Math.min(metrics.widthPixels, metrics.heightPixels);
    }

    private void onPrimary() {
        if (mState == State.RECORDING) {
            mSpeech.stopRecording();
            setState(State.TRANSCRIBING);
        } else if (mState == State.TRANSCRIPT) {
            finish(mTranscript.getText().toString());
        } else if (mState == State.ERROR) {
            restart();
        }
    }

    private void onSecondary() {
        if (mState == State.TRANSCRIPT) {
            sayMore();
        }
    }

    private void onTertiary() {
        if (mState == State.TRANSCRIPT) {
            restart();
        }
    }

    private void sayMore() {
        mAdding = true;
        mErrorInTranscript = false;
        setState(State.RECORDING);
        mSpeech.describe(mLanguageHint, mMaxSeconds, UtubotSilenceGate.DESCRIBE_END_SILENCE_MS, mDescribeListener);
    }

    private void restart() {
        mAdding = false;
        mErrorInTranscript = false;
        mTranscript.setText("");
        setState(State.RECORDING);
        mSpeech.describe(mLanguageHint, mMaxSeconds, UtubotSilenceGate.DESCRIBE_END_SILENCE_MS, mDescribeListener);
    }

    private void showLevel(float rms, int elapsedMs) {
        if (mState != State.RECORDING) {
            return;
        }

        mMeter.setLevel(Math.min(rms / METER_FULL_RMS, 1f));
        mTime.setText(getContext().getString(R.string.utubot_speech_time, clock(elapsedMs), clock(mMaxSeconds * MS_PER_SECOND)));
    }

    private static String clock(int ms) {
        int seconds = ms / MS_PER_SECOND;
        return String.format(java.util.Locale.ROOT, "%d:%02d", seconds / SECONDS_PER_MINUTE, seconds % SECONDS_PER_MINUTE);
    }

    /** Back and Escape close the sheet, OK stops a recording from any focus; the rest is normal focus movement. */
    @Override
    public boolean dispatchKeyEvent(KeyEvent event) {
        int key = event.getKeyCode();
        boolean down = event.getAction() == KeyEvent.ACTION_DOWN;

        if (key == KeyEvent.KEYCODE_BACK || key == KeyEvent.KEYCODE_ESCAPE) {
            if (event.getAction() == KeyEvent.ACTION_UP) {
                close();
            }
            return true;
        }

        boolean ok = key == KeyEvent.KEYCODE_DPAD_CENTER || key == KeyEvent.KEYCODE_ENTER || key == KeyEvent.KEYCODE_NUMPAD_ENTER;

        if (mState == State.RECORDING && ok) {
            if (down && event.getRepeatCount() == 0) {
                onPrimary();
            }
            return true;
        }

        return super.dispatchKeyEvent(event);
    }

    /** Puts the focus on what the owner most likely presses next: Stop while recording, Use this on the review. */
    private void focusPrimary() {
        if (mPrimary.getVisibility() == View.VISIBLE) {
            mPrimary.requestFocus();
        } else {
            requestFocus();
        }
    }

    private void showError(String message) {
        mError = message == null ? "" : message;

        if (mAdding) {
            mAdding = false;
            mErrorInTranscript = true;
            setState(State.TRANSCRIPT);
            return;
        }

        setState(State.ERROR);
    }

    private void finish(String text) {
        String description = text == null ? "" : text.trim();

        if (description.isEmpty()) {
            showError(getContext().getString(R.string.utubot_speech_no_speech));
            return;
        }

        close();
        mOnReady.onDescription(description);
    }

    private void setState(State next) {
        mState = next;
        draw();
    }

    private void draw() {
        boolean recording = mState == State.RECORDING;
        mMeter.setVisibility(recording ? View.VISIBLE : View.GONE);
        mTime.setVisibility(recording ? View.VISIBLE : View.GONE);

        if (recording) {
            mMeter.setLevel(0f);
            mTime.setText(getContext().getString(R.string.utubot_speech_time, clock(0), clock(mMaxSeconds * MS_PER_SECOND)));
        }

        drawState();
        focusPrimary();
    }

    private void drawState() {
        switch (mState) {
            case RECORDING:
                mTitle.setText(R.string.utubot_cut_describe_by_voice);
                mStatus.setText(R.string.utubot_speech_recording);
                mStatus.setVisibility(View.VISIBLE);
                mTranscript.setVisibility(View.GONE);
                mSecondary.setVisibility(View.GONE);
                mTertiary.setVisibility(View.GONE);
                mPrimary.setText(R.string.utubot_speech_stop);
                mPrimary.setVisibility(View.VISIBLE);
                post(mPulse);
                break;

            case TRANSCRIBING:
                mTitle.setText(R.string.utubot_cut_describe_by_voice);
                mStatus.setText(R.string.utubot_speech_transcribing);
                mStatus.setTextColor(MUTED);
                mStatus.setVisibility(View.VISIBLE);
                mTranscript.setVisibility(View.GONE);
                mSecondary.setVisibility(View.GONE);
                mTertiary.setVisibility(View.GONE);
                mPrimary.setVisibility(View.GONE);
                removeCallbacks(mPulse);
                break;

            case TRANSCRIPT:
                mTitle.setText(R.string.utubot_speech_edit);
                mStatus.setText(mErrorInTranscript ? mError : getContext().getString(R.string.utubot_speech_hint));
                mStatus.setTextColor(MUTED);
                mStatus.setVisibility(View.VISIBLE);
                mTranscript.setVisibility(View.VISIBLE);
                mSecondary.setText(R.string.utubot_speech_say_more);
                mSecondary.setVisibility(View.VISIBLE);
                mTertiary.setText(R.string.utubot_speech_start_over);
                mTertiary.setVisibility(View.VISIBLE);
                mPrimary.setText(R.string.utubot_speech_use);
                mPrimary.setVisibility(View.VISIBLE);
                removeCallbacks(mPulse);
                break;

            case ERROR:
            default:
                mTitle.setText(R.string.utubot_cut_describe_by_voice);
                mStatus.setText(mError);
                mStatus.setTextColor(MUTED);
                mStatus.setVisibility(View.VISIBLE);
                mTranscript.setVisibility(View.GONE);
                mSecondary.setVisibility(View.GONE);
                mTertiary.setVisibility(View.GONE);
                mPrimary.setText(R.string.utubot_speech_record_again);
                mPrimary.setVisibility(View.VISIBLE);
                removeCallbacks(mPulse);
                break;
        }
    }

    @Override
    protected void onDetachedFromWindow() {
        mSpeech.cancel();
        super.onDetachedFromWindow();
    }

    @Override
    protected void onWindowVisibilityChanged(int visibility) {
        super.onWindowVisibilityChanged(visibility);

        if (visibility != View.VISIBLE && mActive) {
            mSpeech.cancel();
            close();
        }
    }

    private static Dialog sDialog;

    /**
     * Shows the sheet over the activity in a window of its own, so the player underneath never sees
     * the keys (it would pull the focus to its controls); the video is not touched. Back closes it.
     */
    public static void show(Context context, UtubotClient client, OnDescriptionReady onReady, @Nullable String languageHint, int maxSeconds) {
        Activity activity = activityOf(context);

        if (activity == null) {
            return;
        }

        if (sDialog != null) {
            sDialog.dismiss();
        }

        Dialog dialog = new Dialog(activity, android.R.style.Theme_Translucent_NoTitleBar);
        dialog.requestWindowFeature(Window.FEATURE_NO_TITLE);
        UtubotCutSpeechView view = new UtubotCutSpeechView(activity, client, onReady, languageHint, maxSeconds);
        view.mDialog = dialog;
        dialog.setContentView(view, new ViewGroup.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        dialog.setOnDismissListener(d -> {
            view.mActive = false;
            view.mSpeech.cancel();

            if (sDialog == dialog) {
                sDialog = null;
            }
        });
        sDialog = dialog;
        dialog.show();
        view.focusPrimary();
    }

    private void close() {
        mActive = false;
        mSpeech.cancel();
        removeCallbacks(mPulse);

        if (mDialog != null) {
            mDialog.dismiss();
        }
    }

    @Nullable
    private static Activity activityOf(Context context) {
        Context current = context;

        while (current instanceof ContextWrapper && !(current instanceof Activity)) {
            current = ((ContextWrapper) current).getBaseContext();
        }

        return current instanceof Activity ? (Activity) current : null;
    }
}
