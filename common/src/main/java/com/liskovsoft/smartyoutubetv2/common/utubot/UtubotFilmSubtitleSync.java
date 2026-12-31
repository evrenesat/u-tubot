package com.liskovsoft.smartyoutubetv2.common.utubot;

import androidx.annotation.Nullable;

import org.json.JSONException;
import org.json.JSONObject;

/**
 * The server's answer to a subtitle sync, read from both routes ({@code POST} to start and {@code GET} to poll): the state of the job,
 * the reason it stopped when it did, the one line for the viewer, and — when it finished — the verdict, the offset and scale of the
 * shift and how sure the server is. The TV applies the answer only when {@link #applies()} says so: done, a shift, high confidence.
 */
public final class UtubotFilmSubtitleSync {
    /** The job finished and the server has a verdict */
    public static final String STATE_DONE = "done";
    /** The job stopped with a reason; {@link #message} says it in one line */
    public static final String STATE_FAILED = "failed";
    /** The server shifted the subtitle */
    public static final String VERDICT_SHIFT = "shift";
    /** The server is sure of the shift */
    public static final String CONFIDENCE_HIGH = "high";
    /** The server found a shift and is not sure enough of it: the viewer is asked */
    public static final String CONFIDENCE_MEDIUM = "medium";

    /** The job never finished in time on the TV: not a server answer, the client's own give-up */
    public static final String STATE_TIMEOUT = "timeout";

    /** {@code waiting} while the job runs, then {@link #STATE_DONE} or {@link #STATE_FAILED} */
    public final String state;
    /** Why the job stopped when it failed (never an address), "" otherwise */
    public final String reason;
    /** The one line for the viewer, as the server wrote it; "" when it sent none */
    public final String message;
    /** The server's verdict: {@code shift}, {@code in_sync}, {@code uncertain}, {@code different_cut}; "" while it runs */
    public final String verdict;
    /** The offset of the shift in milliseconds (new cue time = scale * old + offsetMs), 0 when there is none */
    public final long offsetMs;
    /** The scale of the shift (a frame-rate ratio), 1 when there is none */
    public final double scale;
    /** How sure the server is: {@code high}, {@code medium} or {@code low}; "" while it runs */
    @Nullable
    public final String confidence;

    public UtubotFilmSubtitleSync(String state, String reason, String message, String verdict, long offsetMs, double scale,
                                  @Nullable String confidence) {
        this.state = state == null ? "" : state;
        this.reason = reason == null ? "" : reason;
        this.message = message == null ? "" : message;
        this.verdict = verdict == null ? "" : verdict;
        this.offsetMs = offsetMs;
        this.scale = scale;
        this.confidence = confidence;
    }

    public static UtubotFilmSubtitleSync parse(String json) throws JSONException {
        JSONObject answer = new JSONObject(json);

        return new UtubotFilmSubtitleSync(answer.optString("state", ""), answer.optString("reason", ""), answer.optString("message", ""),
                answer.optString("verdict", ""), answer.optLong("offset_ms", 0), answer.optDouble("scale", 1),
                answer.optString("confidence", ""));
    }

    /** The client's own give-up after {@code SYNC_GIVE_UP_MS}: the job may still run on the server, the TV stops asking */
    public static UtubotFilmSubtitleSync gaveUp() {
        return new UtubotFilmSubtitleSync(STATE_TIMEOUT, "timeout", "", "", 0, 1, "");
    }

    /** Whether the job has finished, one way or the other */
    public boolean isFinished() {
        return STATE_DONE.equals(state) || STATE_FAILED.equals(state);
    }

    /** Whether the TV asks the viewer before it applies the answer: done, a shift, medium confidence */
    public boolean asks() {
        return STATE_DONE.equals(state) && VERDICT_SHIFT.equals(verdict) && CONFIDENCE_MEDIUM.equals(confidence);
    }

    /** Whether the TV may apply the answer at once: done, a shift, high confidence */
    public boolean applies() {
        return STATE_DONE.equals(state) && VERDICT_SHIFT.equals(verdict) && CONFIDENCE_HIGH.equals(confidence);
    }
}