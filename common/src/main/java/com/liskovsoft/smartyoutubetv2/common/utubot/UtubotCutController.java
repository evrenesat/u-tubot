package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;
import android.os.SystemClock;
import android.view.KeyEvent;

import androidx.annotation.Nullable;

import com.liskovsoft.mediaserviceinterfaces.data.MediaItemMetadata;
import com.liskovsoft.mediaserviceinterfaces.data.SponsorSegment;
import com.liskovsoft.sharedutils.helpers.Helpers;
import com.liskovsoft.sharedutils.helpers.MessageHelpers;
import com.liskovsoft.sharedutils.mylogger.Log;
import com.liskovsoft.smartyoutubetv2.common.R;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.BasePlayerController;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.controllers.SponsorBlockController;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.OptionItem;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.UiOptionItem;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.AppDialogPresenter;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.manager.PlayerUI;
import com.liskovsoft.smartyoutubetv2.common.app.views.PlaybackView;
import com.liskovsoft.smartyoutubetv2.common.prefs.PlayerTweaksData;
import com.liskovsoft.smartyoutubetv2.common.prefs.SponsorBlockData;
import com.liskovsoft.smartyoutubetv2.common.utubot.cache.FilmCache;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.Cut;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.CutPart;
import com.liskovsoft.sharedutils.rx.RxHelper;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.TimeUnit;

import io.reactivex.disposables.Disposable;

/**
 * Plays the director's cut of the video that plays: the cut's dropped ranges are skipped with the sponsor-skip machinery, one jump past
 * every sponsor segment the destination touches, the skips are dimmed on the seek bar and every skip says "Skipped" with a Back that
 * undoes it for a moment. A seek of the user wins and plays; a cut built for a video of another length is not applied.
 */
public class UtubotCutController extends BasePlayerController implements UtubotCutFollower.Listener {
    private static final String TAG = UtubotCutController.class.getSimpleName();
    private static final long POLL_INTERVAL_MS = 1_000;
    private static final long TOAST_BACK_MS = 5_000;
    private static final long READY_OFFER_MS = 8_000;
    private static final int CUT_DIALOG_ID = 154;
    private static final int READY_DIALOG_ID = 155;
    /** Two presses of the same direction within this window are the jump gesture; a held key never sends a second one */
    private static final long DOUBLE_PRESS_MS = 450;
    @Nullable
    private Video mVideo;
    @Nullable
    private Cut mOpenCut;
    @Nullable
    private Cut mPendingCut;
    @Nullable
    private List<Cut> mReadyCuts;
    /**
     * The explicit choices this TV made itself, per video: their writes reach the backend asynchronously, so a cuts answer that
     * still carries the old choice must not undo them. A pick lasts until the backend confirms it or the video is left; an off
     * lasts until the viewer picks a cut here again.
     */
    private final Map<String, String> mLocalPicks = new HashMap<>();
    private final Set<String> mLocalOffs = new HashSet<>();
    @Nullable
    private Cut mCut;
    /**
     * The last cut that was applied to this video and then turned off, so the one-press button can turn it back on. {@link #turnOff()}
     * remembers it; a different video ({@link #onNewVideo}) or a new apply ({@link #apply}) clears it.
     */
    @Nullable
    private Cut mLastCut;
    @Nullable
    private Cut mOfferingCut;
    @Nullable
    private UtubotCutSkipper mSkipper;
    /**
     * Whether the applied cut's skipping is on: a cut can be selected with its skipping off, so the cut-out parts can be watched; the
     * cut stays selected and the dimmed skips stay on the bar, and turning it back on resumes the cut. On by the time a cut applies.
     */
    private boolean mSkipActive = true;
    /**
     * The playback position the last seek started from, so a seek's landing can be snapped to a kept part in the direction of the move
     */
    private long mSeekFromPos = -1;
    @Nullable
    private Disposable mPoll;
    /** The last cut-time label written to the player button, so a tick that computes the same string does not rewrite it */
    private String mLastCutLabel;
    @Nullable
    private UtubotCutBadge mBadge;
    private UtubotCutBadge mChip;
    private int mLastJumpKey;
    private long mLastJumpKeyMs;
    private long mLastJumpPositionMs;
    /**
     * The playback has shown its first frame (onPlay: the video renderer is ready): a seek before it flushes a decoder that has
     * produced no output yet and can lose its codec-specific data, so a cut's jump waits for it
     */
    private boolean mFirstFrameShown;
    /** A jump the cut asked for before the first frame: the destination and the skipped position, run once the first frame shows */
    private long mPendingJumpMs = -1;
    private long mPendingJumpFromMs = -1;

    @Override
    public void onNewVideo(Video item) {
        // The Apply offer of the video that just ended is stale: its one press would apply the old video's cut
        dismissReadyOffer();
        mReadyCuts = null;
        mFirstFrameShown = false;

        // A pick that never got the backend's confirmation only guarded the open it was made for
        boolean newVideo = mVideo != null && !Helpers.equals(mVideo.videoId, item != null ? item.videoId : null);

        if (newVideo) {
            mLocalPicks.remove(mVideo.videoId);
        }

        mOfferingCut = null;

        // A cut that waits to be applied is re-armed too: stopSkipping clears it, and a reload of the same video comes before the length
        // is known sometimes
        Cut rearm = mCut != null ? mCut : mPendingCut;

        if (mOpenCut != null) {
            // The picker of a video that wasn't playing yet asked for this cut of this video: it is applied as the video opens
            if (Helpers.equals(mOpenCut.videoId, item != null ? item.videoId : null)) {
                rearm = mOpenCut;
            }

            mOpenCut = null;
        }

        stopSkipping();

        if (item == null || rearm == null || !Helpers.equals(rearm.videoId, item.videoId)) {
            UtubotCutSeekBar.setCut(item == null ? null : item.videoId, null);
            mCut = null;
            mPendingCut = null; // a cut that waited for another video must not claim a different length for this one
        } else {
            // The same video plays again (a reload, the playback queue): the skipper and the poll are gone with stopSkipping, so the
            // cut is re-applied like a fresh one once the length is known
            mPendingCut = rearm;
            mCut = null;
            startPolling();
        }

        mVideo = item;

        // After the old video's cut is disposed of above: a turnOff on the way out would otherwise remember it for the video that
        // just ended, and the one-press button would show "Cut on" for a cut that is not this video's
        if (newVideo) {
            mLastCut = null;
        }

        showMenuCutLabel();
        updateCutSkipButton();
        updateCutOnButton();
        updateEndingTime();

        if (item != null && item.videoId != null && UtubotSettings.instance(getContext()).isConfigured()) {
            // A film names its release in the meta (the backend knows its id only from it); a YouTube video needs none. The release
            // is remembered so a ready cut of it opens in the film player later (the notice and the inbox only know its id)
            if (item.isFilm()) {
                new UtubotFilmReleases(getContext()).remember(item.film, System.currentTimeMillis());
            }

            UtubotManager.instance(getContext()).followCuts(item.videoId, item.isFilm() ? UtubotMeta.from(item) : null, this);
        }
    }

    @Override
    public void onVideoLoaded(Video item) {
        tryApplyPending();
    }

    @Override
    public void onMetadata(MediaItemMetadata metadata) {
        tryApplyPending();
    }

    @Override
    public void onEngineInitialized() {
        mFirstFrameShown = false;

        // The seek bar was reset with the engine: a cut that stayed applied comes back on, and a cut that was still waiting for
        // the length before the release is tried again
        if (mCut != null || mPendingCut != null) {
            if (mCut != null) {
                mPendingCut = mCut;
                mCut = null;
                mSkipper = null;
            }

            startPolling();
            tryApplyPending();
        }

        // A ready-cuts answer that arrived before the engine was initialized is offered now, so a video whose cuts are already
        // built does not start uncut and lose the offer
        showReadyOffers();
    }

    @Override
    public void onSeekEnd() {
        if (mSkipper != null && getPlayer() != null) {
            seekEndInCut(getPlayer().getPositionMs());
        }

        updateBadge();
        updateEndingTime();
    }

    @Override
    public void onControlsShown(boolean shown) {
        updateCutChip(shown);
    }

    @Override
    public void onPlay() {
        mFirstFrameShown = true;
        runPendingJump();
    }

    /**
     * A seek of the user wins and plays, but stays in the kept parts: it moves in cut time and never lands in a cut-out part, so one
     * inside a dropped range snaps to the range's edge in the direction of the move. With the skipping off the seek lands where the
     * user put it, and the cut resumes on the next play.
     */
    private void seekEndInCut(long pos) {
        if (!mSkipActive) {
            mSkipper.onSeek(pos);
            return;
        }

        boolean forward = pos >= mSeekFromPos;
        long toPos = mSkipper.snapToKept(pos, forward);
        mSeekFromPos = toPos;

        if (toPos != pos) {
            getPlayer().setPositionMs(toPos);
        }

        mSkipper.onSeek(toPos);
    }

    /**
     * The double press of the configured direction jumps to the next or the previous kept part. The gesture is guarded: while the
     * controls or the suggestions overlay owns the D-pad it never takes a press, and neither does it in a direction the player's
     * quick skip would consume (that press loads another video). Any other key breaks the pair. A single press, a held key and a
     * press without an applied cut all pass through and keep their meaning.
     */
    @Override
    public boolean onKeyDown(int keyCode) {
        if (mCut == null || mSkipper == null || getContext() == null) {
            resetJumpPress();
            return false;
        }

        int binding = UtubotSettings.instance(getContext()).getCutJumpBinding();

        if (binding == UtubotSettings.CUT_JUMP_OFF) {
            resetJumpPress();
            return false;
        }

        boolean upDown = binding == UtubotSettings.CUT_JUMP_UP_DOWN;
        int nextKey = upDown ? KeyEvent.KEYCODE_DPAD_UP : KeyEvent.KEYCODE_DPAD_RIGHT;
        int previousKey = upDown ? KeyEvent.KEYCODE_DPAD_DOWN : KeyEvent.KEYCODE_DPAD_LEFT;

        if (keyCode != nextKey && keyCode != previousKey) {
            // Right, Up, Right must not be a double press: every other key breaks the pair
            resetJumpPress();
            return false;
        }

        if (!canJump(upDown)) {
            resetJumpPress();
            return false;
        }

        long now = SystemClock.uptimeMillis();
        boolean isSecondPress = keyCode == mLastJumpKey && now - mLastJumpKeyMs <= DOUBLE_PRESS_MS;

        if (!isSecondPress) {
            mLastJumpKey = keyCode;
            mLastJumpKeyMs = now;
            // The first press still runs the player's normal seek, so the pair remembers where the gesture started: the jump is
            // computed from that position, not from where the seek left the playback
            mLastJumpPositionMs = getPlayer().getPositionMs();
            return false; // the first press does what it always does
        }

        long fromMs = mLastJumpPositionMs;
        resetJumpPress();
        jumpToKeptPart(keyCode == nextKey, fromMs);

        return true; // the gesture is consumed, also when no kept part is left: it must not fall through to a seek
    }

    /**
     * The gesture does not take over a press the player's own controls need: the overlay (controls or suggestions) owns the D-pad,
     * and a quick-skip direction would load the next or previous video instead
     */
    private boolean canJump(boolean upDown) {
        PlaybackView player = getPlayer();
        Video video = getVideo();

        if (player == null || video == null) {
            return false;
        }

        if (player.isOverlayShown() || player.isSuggestionsShown()) {
            return false;
        }

        PlayerTweaksData tweaks = getPlayerTweaksData();
        boolean quickSkip = upDown
                ? (video.belongsToShortsGroup() ? tweaks.isQuickSkipShortsAltEnabled() : tweaks.isQuickSkipVideosAltEnabled())
                : (video.belongsToShortsGroup() ? tweaks.isQuickSkipShortsEnabled() : tweaks.isQuickSkipVideosEnabled());

        return !quickSkip;
    }

    private void resetJumpPress() {
        mLastJumpKey = 0;
        mLastJumpKeyMs = 0;
        mLastJumpPositionMs = 0;
    }

    /**
     * A key the player's own UI consumed before this controller (OK, Back, a menu or a number, a media key) breaks the pair too:
     * those presses never reach {@link #onKeyDown}.
     */
    public void resetJumpGesture() {
        resetJumpPress();
    }

    @Override
    public void onEngineReleased() {
        // The engine is released for a format change, a restart at the fixer, or a home round trip: the video stays and a
        // VideoLoaderController load follows with no onNewVideo, so the cut's follower must stay too (the menu's next request is
        // still followed). A cut that was ready but still waiting for the length stays pending; onEngineInitialized re-arms the
        // applied one, restarts the poll and tries the pending one. Only onFinish ends the follower.
        Cut rearm = mPendingCut;
        stopSkipping();
        mPendingCut = rearm;
        mFirstFrameShown = false;
    }

    @Override
    public void onFinish() {
        stopSkipping();
        mReadyCuts = null;
        mFirstFrameShown = false;
        destroyBadge();
        mCut = null; // the playback is gone: a picker of this video from a list starts it again, with its cut carried to the player
        updateCutSkipButton();

        // A pick guarded this open only; an off still guards the next open until the viewer picks a cut here again
        if (mVideo != null) {
            mLocalPicks.remove(mVideo.videoId);
        }

        stopFollowing();
    }

    //region The follower's answers

    @Override
    public void onCutReady(String videoId, Cut cut, boolean requested) {
        Video video = getVideo();

        if (!isLivePlayer() || !Helpers.equals(videoId, video != null ? video.videoId : null)) {
            return;
        }

        // A request followed from the list can become ready after the viewer picked or turned off a cut here: that explicit choice
        // wins over the older request, like it wins over a stale cuts answer
        if (blocksSelection(videoId, cut)) {
            return;
        }

        String ready = readyText(cut);

        // A cut this TV waited for is applied from the current position; a cut that was already there when the video opened
        // is offered with a one-press Apply, unless it was picked before the video opened (then it applies by itself).
        if (requested) {
            MessageHelpers.showMessage(getContext(), ready);
            applyReadyCut(cut);
        } else if (!isApplied(cut) && !isQueued(cut)) {
            if (UtubotSettings.instance(getContext()).isApplyReadyCutsEnabled()) {
                MessageHelpers.showMessage(getContext(), ready);
                applyReadyCut(cut);
            } else {
                offerReadyCut(cut, ready);
            }
        }
    }

    @Override
    public void onCutChosen(String videoId, Cut cut) {
        if (!Helpers.equals(videoId, currentVideoId()) || isApplied(cut) || isQueued(cut)) {
            return;
        }

        // The cuts answer can still carry the choice this TV just replaced or turned off: its write is asynchronous and the
        // answer may have been built before it landed. The explicit local pick wins over that stale selection.
        if (blocksSelection(videoId, cut)) {
            return;
        }

        // The chosen cut is queued even before the player's engine is initialized (the cuts answer can land while the view
        // starts): it applies once the engine is initialized and the length is known, like a cut carried from a list
        applyCutWhenPossible(cut);
    }

    @Override
    public void onCutsReady(String videoId, List<Cut> cuts) {
        if (!Helpers.equals(videoId, currentVideoId()) || blocksOffer(videoId)) {
            return;
        }

        List<Cut> offered = new ArrayList<>();

        for (Cut cut : cuts) {
            if (!isApplied(cut) && !isQueued(cut)) {
                offered.add(cut);
            }
        }

        if (offered.isEmpty()) {
            mReadyCuts = null;
            return;
        }

        if (!isLivePlayer()) {
            // The cuts answer can land before the engine is initialized (the open runs before startView): the offer waits for
            // the player instead of being dropped
            mReadyCuts = offered;
            return;
        }

        mReadyCuts = null;
        offerReadyCuts(offered);
    }

    //endregion

    /**
     * The player button opens the cut picker of the video that plays (the video menu's picker without leaving the player)
     */
    @Override
    public void onButtonClicked(int buttonId, int buttonState) {
        Video video = getVideo();

        if (buttonId == R.id.action_utubot_cut && video != null) {
            UtubotMenu.showCuts(getContext(), video);
        } else if (buttonId == R.id.action_utubot_cut_skip) {
            toggleSkipping();
        } else if (buttonId == R.id.action_utubot_cut_on) {
            toggleCut();
        }
    }

    /**
     * Holding the cut button while a video plays starts a custom cut by voice with the viewer's default mode
     */
    @Override
    public void onButtonLongClicked(int buttonId, int buttonState) {
        Video video = getVideo();

        if (buttonId == R.id.action_utubot_cut && video != null) {
            UtubotMenu.describeByVoice(getContext(), video, null);
        }
    }

    //region The picker's actions

    /**
     * Picking the applied cut turns it off; picking a ready cut in the picker of the video that plays applies it now. The picker of
     * a video that isn't playing yet answers false: the caller starts the video with {@link #applyOnOpen(Cut)}.
     *
     * @return true when the picker acted on the video that plays (applied, turned off, queued for the length, or refused for a
     *         real length mismatch); false when no player of this video is running
     */
    public boolean toggle(Cut cut) {
        if (!isPlayingVideo(cut)) {
            // A picker opened from a list has no player of this video: nothing here to toggle, no length claim to make, and a cut
            // left in memory after an earlier playback is not "applied" to anything
            return false;
        }

        if (isApplied(cut)) {
            turnOff();
            return true;
        }

        long durationMs = getPlayer().getDurationMs();

        if (durationMs <= 0) {
            // Length not known yet: the cut waits for it, like a cut that came ready before the stream did
            noteLocalPick(cut);
            rememberCutChoice(cut);
            mPendingCut = cut;
            startPolling();
            return true;
        }

        if (!UtubotCutSkipper.matchesDuration(cut, durationMs, UtubotCutSkipper.toleranceFor(getVideo()))) {
            MessageHelpers.showLongMessage(getContext(), getContext().getString(R.string.utubot_cut_other_length));
            return true;
        }

        noteLocalPick(cut);
        rememberCutChoice(cut);
        mPendingCut = null;
        apply(cut);
        return true;
    }

    /**
     * The player's toggle button: with a cut applied it turns the cut's skipping off — the cut stays selected and the cut-out parts
     * can be watched, resuming the cut when toggled back on. No cut selected means nothing to toggle.
     *
     * @return true when a cut was applied and the toggle flipped it
     */
    public boolean toggleSkipping() {
        if (mCut == null || mSkipper == null || getPlayer() == null) {
            return false;
        }

        mSkipActive = !mSkipActive;

        if (mSkipActive) {
            // Resuming the cut: if the playback is inside a dropped range, jump out once, like applying a cut
            long positionMs = getPlayer().getPositionMs();
            UtubotCutSkipper.Decision decision = mSkipper.onAppliedAt(positionMs);

            if (decision.isJump()) {
                skipTo(decision.jumpToMs, positionMs);
            }
        } else {
            clearPendingJump();
        }

        updateCutSkipButton();
        updateEndingTime();
        return true;
    }

    /**
     * The one-press button in the control bar: with a cut applied it turns the cut off (keeping the playback position); with no cut
     * applied but a last cut remembered it turns that cut back on. The remembered cut waits for the length like any pending cut and
     * stays remembered until it applies or the video changes; a length that no longer matches drops it and hides the button. Returns
     * false when the button cannot act.
     *
     * @return true when the button acted (cut turned off, turned back on, or waiting for the length)
     */
    public boolean toggleCut() {
        if (mCut != null) {
            turnOff();
            return true;
        }

        if (mLastCut != null) {
            Video video = getVideo();

            if (video == null || !Helpers.equals(video.videoId, mLastCut.videoId)) {
                // The remembered cut is not the video that plays: the button must not stay a press that does nothing
                mLastCut = null;
                updateCutOnButton();
                return false;
            }

            if (!isLivePlayer()) {
                // The engine is released for a moment (a format change, the fixer's restart): the video is the same, so the memory
                // stays and the press works once the engine is back
                return false;
            }

            long durationMs = getPlayer().getDurationMs();

            if (durationMs <= 0) {
                // Length not known yet: the remembered cut waits for it, the button stays visible until the cut applies (apply
                // clears mLastCut) or the video changes (onNewVideo clears it)
                mPendingCut = mLastCut;
                startPolling();
                return true;
            }

            if (UtubotCutSkipper.matchesDuration(mLastCut, durationMs, UtubotCutSkipper.toleranceFor(video))) {
                Cut cut = mLastCut;
                noteLocalPick(cut);
                rememberCutChoice(cut);
                apply(cut); // clears mLastCut once the cut is on; a player gone by then keeps it for a retry
                return true;
            }

            // The video plays another length now: the remembered cut can never come back, so the button goes away instead of a
            // press that does nothing. The cut that waited for the length as this remembered one goes with it; a different cut
            // that waits for its own apply stays pending
            if (isQueued(mLastCut)) {
                mPendingCut = null;
            }

            mLastCut = null;
            updateCutOnButton();
            MessageHelpers.showLongMessage(getContext(), getContext().getString(R.string.utubot_cut_other_length));
        }

        return false;
    }

    /**
     * The picker was opened for a video that isn't playing (a card of a list): this cut applies once that video opens. Another
     * video drops it; a video of another length refuses it with the plain length message.
     */
    public void applyOnOpen(Cut cut) {
        if (cut == null || cut.videoId == null) {
            return;
        }

        noteLocalPick(cut);
        rememberCutChoice(cut);
        mOpenCut = cut;
    }

    /**
     * A cut is applied to the video that plays
     */
    public boolean isApplied(Cut cut) {
        return mCut != null && Helpers.equals(mCut.videoId, cut.videoId) && Helpers.equals(mCut.label, cut.label);
    }

    /**
     * Whether this cut is already applied or waiting for the length of the video that plays
     */
    public boolean hasCut(Cut cut) {
        return isApplied(cut) || isQueued(cut);
    }

    /**
     * The player has taken over this ready cut of the video that plays: applied, waiting for the length, or offered with Apply. The
     * app-wide notice must not also ask "Play?" for a cut the player is already handling, even though the player's follower clears
     * its request the moment the cut is ready.
     */
    public boolean isHandlingReadyCut(Cut cut) {
        return isPlayingVideo(cut) && (hasCut(cut) || isOffered(cut));
    }

    private boolean isOffered(Cut cut) {
        return mOfferingCut != null && Helpers.equals(mOfferingCut.videoId, cut.videoId)
                && Helpers.equals(mOfferingCut.label, cut.label);
    }

    /**
     * The video is the one this player really has started: a remembered video of a closed player or a released engine is not playing
     */
    public boolean isPlaying(@Nullable String videoId) {
        Video video = getVideo();

        return videoId != null && isLivePlayer() && video != null && Helpers.equals(video.videoId, videoId);
    }

    /**
     * A director's cut is applied to the video that plays: while this is true, the sponsor block stays fully off (no skip, no prompt)
     * so the two do not fight over the same section (u·tubot#145). It goes off again when the cut is taken off or the video has no
     * active cut.
     */
    public boolean isCutActive() {
        return mCut != null;
    }

    /**
     * The cut that plays: the applied cut while its skipping is on. With the skipping off the full video plays, even though the cut
     * stays selected, so callers that follow the cut's time treat it as off.
     */
    @Nullable
    public Cut getPlayingCut() {
        return mSkipActive ? mCut : null;
    }

    /**
     * A video is live in this player: a cut ordered from a thumbnail screen must never be forced over a playing video, so the ready cut
     * of another video is asked, not started. A destroyed view or a released engine carries no toggle and no length claim either
     * ({@link #isLivePlayer}), so this stays false for them.
     */
    public boolean hasLivePlayer() {
        return isLivePlayer() && getVideo() != null;
    }

    /**
     * The video that plays: a destroyed view returned by the presenter, or one whose engine is released, carries the last video but is
     * no playback (a list picker for that video must start it again through {@link #applyOnOpen(Cut)}, not toggle a cut here)
     */
    private boolean isPlayingVideo(Cut cut) {
        Video video = getVideo();

        return cut != null && isLivePlayer() && video != null && Helpers.equals(video.videoId, cut.videoId);
    }

    private boolean isLivePlayer() {
        PlaybackView player = getPlayer();

        return player != null && player.isEngineInitialized();
    }

    /**
     * The video the follower is following: the open recorded it before the player existed, so a cuts answer that lands before
     * startView still matches its video
     */
    private String currentVideoId() {
        if (mVideo != null && mVideo.videoId != null) {
            return mVideo.videoId;
        }

        Video video = getVideo();

        return video != null ? video.videoId : null;
    }

    private boolean isQueued(Cut cut) {
        return mPendingCut != null && Helpers.equals(mPendingCut.videoId, cut.videoId)
                && Helpers.equals(mPendingCut.label, cut.label);
    }

    /**
     * A selection of the follower that would undo an explicit local choice whose write may still be in flight: the local pick or
     * off wins until the backend's answer carries it.
     */
    private boolean blocksSelection(String videoId, Cut cut) {
        if (videoId == null) {
            return false;
        }

        if (mLocalOffs.contains(videoId)) {
            return true;
        }

        if (!mLocalPicks.containsKey(videoId)) {
            return false;
        }

        if (choiceKey(cut).equals(mLocalPicks.get(videoId))) {
            // The backend now carries the pick: the next answer can speak for it again
            mLocalPicks.remove(videoId);
            return false;
        }

        return true;
    }

    /**
     * No offer while this TV's own pick or off has not reached the backend: a stale ready list would offer cuts the viewer just
     * replaced or turned off.
     */
    private boolean blocksOffer(String videoId) {
        return videoId != null && (mLocalOffs.contains(videoId) || mLocalPicks.containsKey(videoId));
    }

    /**
     * An explicit pick of this TV: it wins over a cuts answer that was built before the choice write landed.
     */
    private void noteLocalPick(Cut cut) {
        if (cut == null || cut.videoId == null) {
            return;
        }

        mLocalOffs.remove(cut.videoId);
        mLocalPicks.put(cut.videoId, choiceKey(cut));
    }

    /**
     * The viewer turned the cut off for this video on this TV: a stale answer must not bring a choice back while the off write is
     * still on its way.
     */
    private void noteLocalOff(@Nullable String videoId) {
        if (videoId == null) {
            return;
        }

        mLocalPicks.remove(videoId);
        mLocalOffs.add(videoId);
    }

    private static String choiceKey(Cut cut) {
        return cut.presetId != null ? cut.presetId : (cut.label != null ? cut.label : "");
    }

    private void turnOff() {
        if (mCut == null) {
            // Nothing applied: no off to write and no cut to remember; a stray call must not wipe mLastCut either
            return;
        }

        stopSkipping();
        FilmCache.onCut(mVideo != null ? mVideo.videoId : null, null);
        UtubotCutSeekBar.setCut(mVideo != null ? mVideo.videoId : null, null);
        UtubotCutSeekBar.paint(getPlayer());
        mLastCut = mCut;
        mCut = null;
        showMenuCutLabel();
        updateCutSkipButton();
        updateCutOnButton();
        updateEndingTime();

        if (mVideo != null && mVideo.videoId != null && UtubotSettings.instance(getContext()).isConfigured()) {
            noteLocalOff(mVideo.videoId);
            UtubotManager.instance(getContext()).forgetCutChoice(mVideo.videoId);
        }
    }

    //endregion

    /** The kept parts of a cut as [from, to) in ms, for the film disk cache to fetch first */
    private static List<long[]> keptRanges(Cut cut) {
        List<long[]> ranges = new ArrayList<>();

        for (CutPart part : cut.parts) {
            ranges.add(new long[]{part.startMs, part.endMs});
        }

        return ranges;
    }

    private void apply(Cut cut) {
        if (!isLivePlayer()) {
            return;
        }

        mCut = cut;
        mLastCut = null;
        mPendingCut = null; // the cut is on: a press that waited for the length must not apply it a second time
        mSkipActive = true;
        FilmCache.onCut(cut.videoId, keptRanges(cut));
        mSkipper = new UtubotCutSkipper(cut, activeSponsorSegments(), this::isSponsorSegmentSkipped);
        resetJumpPress();
        UtubotCutSeekBar.setCut(cut.videoId, UtubotCutSeekBar.segmentsFor(cut, getPlayer().getDurationMs()));
        UtubotCutSeekBar.paint(getPlayer());
        mLastCutLabel = null;
        refreshCutLabel();
        updateCutSkipButton();
        updateCutOnButton();
        startPolling();
        showLegendOnce();

        // Applying a cut is an explicit act, not a seek: when the playback is already inside a dropped range (an intro drop the video
        // plays in, or a cut picked up mid-drop), it jumps once to the end of it, with the usual Skipped toast as the undo
        long positionMs = getPlayer().getPositionMs();
        mSeekFromPos = positionMs;
        clearPendingJump();
        UtubotCutSkipper.Decision decision = mSkipper.onAppliedAt(positionMs);

        if (decision.isJump()) {
            skipTo(decision.jumpToMs, positionMs);
        }

        updateBadge();
        updateEndingTime();
    }

    /**
     * A cut waits to be applied until the length of the video is known: only a cut of the same length is one of this video
     */
    private void tryApplyPending() {
        Cut cut = mPendingCut;

        if (cut == null || !isLivePlayer()) {
            return;
        }

        Video video = getVideo();

        if (video == null || !Helpers.equals(cut.videoId, video.videoId)) {
            // The playback moved on: the old video's cut is not this video's, and its length must not be compared to this one
            mPendingCut = null;
            UtubotCutSeekBar.setCut(cut.videoId, null);
            UtubotCutSeekBar.paint(getPlayer());
            stopPolling();
            return;
        }

        long durationMs = getPlayer().getDurationMs();

        if (durationMs <= 0) {
            return; // not known yet: the poll tick tries again
        }

        mPendingCut = null;

        if (!UtubotCutSkipper.matchesDuration(cut, durationMs, UtubotCutSkipper.toleranceFor(video))) {
            Log.d(TAG, "Not applying the cut of %s: built for %s ms, the video is %s ms", cut.videoId, cut.durationMs, durationMs);
            MessageHelpers.showLongMessage(getContext(), getContext().getString(R.string.utubot_cut_other_length));
            UtubotCutSeekBar.setCut(cut.videoId, null); // a re-armed cut may have left its dims on the bar
            UtubotCutSeekBar.paint(getPlayer());
            stopPolling();
            return;
        }

        apply(cut);
    }

    private void startPolling() {
        if (mPoll != null && !mPoll.isDisposed()) {
            return;
        }

        if (!isLivePlayer()) {
            return;
        }

        // NOTE: like the sponsor block's watcher: no player access from where the interval is created
        mPoll = RxHelper.interval(POLL_INTERVAL_MS, TimeUnit.MILLISECONDS).subscribe(
                tick -> tick(),
                error -> Log.d(TAG, "The cut watcher stopped: %s", error.getMessage())
        );
    }

    private void stopPolling() {
        RxHelper.disposeActions(mPoll);
    }

    private void tick() {
        if (!isLivePlayer() || mVideo == null || mVideo.isLive) {
            return;
        }

        if (mPendingCut != null) {
            tryApplyPending();
        }

        if (mPendingJumpMs >= 0 && getPlayer().isPlaying()) {
            runPendingJump();
        }

        mSeekFromPos = getPlayer().getPositionMs();

        if (mCut != null) {
            refreshCutLabel();
            updateEndingTime();
        }
        updateBadge(); // a paused playback inside a cut-out keeps the badge and its countdown

        if (!mSkipActive || mSkipper == null || mCut == null || !getPlayer().isPlaying()) {
            return;
        }

        long positionMs = getPlayer().getPositionMs();
        UtubotCutSkipper.Decision decision = mSkipper.onPosition(positionMs, getSpeed());

        if (decision.isJump()) {
            skipTo(decision.jumpToMs, positionMs);
        }

        updateBadge();
    }

    /**
     * The next or the previous kept part of the applied cut, counted from where the gesture started (the first press still ran the
     * player's normal seek in between). The next jump goes past the sponsor segments the destination touches, like every other cut
     * jump. A direction with no part left moves nowhere (the second press is already consumed).
     */
    private void jumpToKeptPart(boolean next, long positionMs) {
        PlaybackView player = getPlayer();

        if (player == null || mCut == null || mSkipper == null) {
            return;
        }

        long targetMs = next ? UtubotCutNavigator.nextPartStartMs(mCut, positionMs)
                : UtubotCutNavigator.previousPartStartMs(mCut, positionMs);

        if (targetMs == UtubotCutNavigator.NONE) {
            return;
        }

        seekToKeptPart(targetMs, next);
    }

    /**
     * The one place a jump to a kept part's start lands (the double press here, a part picked in the list): going forward it passes the
     * sponsor segments the destination touches, like every other cut jump, and it never goes past the end of the video.
     */
    void seekToKeptPart(long partStartMs, boolean forward) {
        PlaybackView player = getPlayer();

        if (player == null) {
            return;
        }

        // Without an applied cut (a part picked before applying it) there is no skipper: a plain seek to the part
        long destinationMs = forward && mSkipper != null ? mSkipper.destination(partStartMs) : partStartMs;
        long durationMs = player.getDurationMs();

        if (durationMs > 0) {
            destinationMs = Math.min(destinationMs, durationMs);
        }

        player.setPositionMs(destinationMs);
        updateBadge();
        updateEndingTime();
    }

    /**
     * The cut that is applied to this video now (its skipping may be paused), null when none is
     */
    @Nullable
    public Cut getAppliedCut(@Nullable String videoId) {
        return mCut != null && isLivePlayer() && Helpers.equals(mCut.videoId, videoId) ? mCut : null;
    }

    /**
     * "Play without the cut": the applied cut is taken off in one press and the playback stays where it is
     *
     * @return true when a cut was on
     */
    public boolean watchFullVersion() {
        if (mCut == null) {
            return false;
        }

        turnOff();
        return true;
    }

    /**
     * The small "Cut: name" label over the video while a cut plays. It shows only with the controls overlay and only when the
     * setting is on, so it does not sit over the video while the controls are hidden.
     *
     * @param controlsShown whether the controls overlay is up now: the player's callback passes what it delivered, the other
     *                      paths read the player's own flag
     */
    private void updateCutChip(boolean controlsShown) {
        Cut cut = mCut;
        PlaybackView player = getPlayer();
        Context context = getContext();

        if (cut == null || !mSkipActive || player == null || context == null) {
            if (mChip != null) {
                mChip.hide();
            }

            return;
        }

        if (!UtubotSettings.instance(context).isCutIndicatorEnabled() || !controlsShown) {
            if (mChip != null) {
                mChip.hide();
            }

            return;
        }

        if (mChip == null) {
            mChip = UtubotCutBadge.attachTopEnd(context);
        }

        if (mChip != null) {
            String name = cut.label != null ? cut.label : context.getString(R.string.utubot_cut);
            mChip.show(context.getString(R.string.utubot_cut_chip, name));
        }
    }

    /**
     * The chip follows the setting and the overlay from outside the player's events: the settings write (the cut indicator switch)
     * calls this, so turning the setting off hides a showing chip at once.
     */
    public void refreshCutChip() {
        PlaybackView player = getPlayer();
        updateCutChip(player != null && player.isOverlayShown());
    }

    private void updateBadge() {
        Cut cut = mCut;
        PlaybackView player = getPlayer();

        if (cut == null || player == null || getContext() == null) {
            hideBadge();
            return;
        }

        UtubotCutNavigator.Badge state = UtubotCutNavigator.badgeAt(cut, player.getPositionMs());

        if (!state.visible) {
            hideBadge();
            return;
        }

        if (mBadge == null) {
            mBadge = UtubotCutBadge.attach(getContext());
        }

        if (mBadge == null) {
            return;
        }

        if (state.hasNext()) {
            long remainingMs = Math.max(0, state.remainingMs);
            remainingMs = ((remainingMs + 999) / 1_000) * 1_000; // the countdown never shows 0:00 before the part starts
            mBadge.show(getContext().getString(R.string.utubot_cut_outside, formatLength(remainingMs)));
        } else {
            mBadge.show(getContext().getString(R.string.utubot_cut_outside_last));
        }
    }

    private void hideBadge() {
        if (mBadge != null) {
            mBadge.hide();
        }
    }

    private void destroyBadge() {
        if (mChip != null) {
            mChip.destroy();
            mChip = null;
        }

        if (mBadge != null) {
            mBadge.destroy();
            mBadge = null;
        }
    }

    /**
     * The colours and the jump gesture are new the first time a cut is applied: said once, then never again.
     */
    private void showLegendOnce() {
        Context context = getContext();

        if (context == null) {
            return;
        }

        UtubotSettings settings = UtubotSettings.instance(context);

        if (settings.isCutLegendShown()) {
            return;
        }

        settings.setCutLegendShown(true);

        String jump = "";
        int binding = settings.getCutJumpBinding();

        if (binding == UtubotSettings.CUT_JUMP_LEFT_RIGHT) {
            jump = context.getString(R.string.utubot_cut_legend_jump_left_right);
        } else if (binding == UtubotSettings.CUT_JUMP_UP_DOWN) {
            jump = context.getString(R.string.utubot_cut_legend_jump_up_down);
        }

        MessageHelpers.showLongMessage(context, context.getString(R.string.utubot_cut_legend, jump));
    }

    private void skipTo(long toMs, long fromMs) {
        long durationMs = getPlayer().getDurationMs();

        if (durationMs > 0) {
            toMs = Math.min(toMs, durationMs); // position may exceed real media length
        }

        if (toMs <= fromMs) {
            return;
        }

        if (!isFirstFrameShown()) {
            // A flush before the first frame can lose the decoder's codec-specific data: wait until the frame shows
            mPendingJumpMs = toMs;
            mPendingJumpFromMs = fromMs;
            return;
        }

        getPlayer().setPositionMs(toMs);
        showSkippedToast(fromMs, toMs - fromMs);
        updateEndingTime();
    }

    /**
     * Whether the decoder has shown a frame: onPlay (the video renderer is ready) or the playback running, which needs the same ready
     * state
     */
    private boolean isFirstFrameShown() {
        return mFirstFrameShown || (getPlayer() != null && getPlayer().isPlaying());
    }

    private void runPendingJump() {
        if (mPendingJumpMs < 0 || getPlayer() == null) {
            return;
        }

        long toMs = mPendingJumpMs;
        long fromMs = mPendingJumpFromMs;
        clearPendingJump();
        skipTo(toMs, fromMs);
    }

    /**
     * "Skipped 1:20" with a Back that returns to the skipped part, for a moment. The last drop of a cut that ends before the video
     * end says "End of cut" instead, with the same back as "Watch the rest". Nothing extra while another dialog is up.
     */
    private void showSkippedToast(long skippedFromMs, long skippedMs) {
        AppDialogPresenter dialogPresenter = AppDialogPresenter.instance(getContext());

        if (dialogPresenter.isDialogShown() || getPlayer().isSuggestionsShown()) {
            return;
        }

        getPlayer().showControls(false);

        boolean cutEnd = isCutEnd(mCut, skippedFromMs);
        long backToMs = skippedFromMs;
        OptionItem back = UiOptionItem.from(getContext().getString(
                cutEnd ? R.string.utubot_cut_watch_rest : R.string.utubot_cut_back), option -> {
            dialogPresenter.goBack();
            getPlayer().setPositionMs(backToMs);
        });

        dialogPresenter.appendSingleButton(back);
        dialogPresenter.setCloseTimeoutMs(TOAST_BACK_MS);
        dialogPresenter.enableTransparent(true);
        dialogPresenter.enableOverlay(true);
        dialogPresenter.enableExpandable(false);
        dialogPresenter.setId(CUT_DIALOG_ID);
        dialogPresenter.showDialog(cutEnd ? getContext().getString(R.string.utubot_cut_end)
                : getContext().getString(R.string.utubot_cut_skipped, formatLength(skippedMs)));
    }

    /**
     * The last dropped range of the cut reaches the video end: this jump ends the cut rather than skipping a middle drop
     */
    public static boolean isCutEnd(@Nullable Cut cut, long fromMs) {
        if (cut == null || cut.durationMs <= 0 || cut.skipRangesMs == null || cut.skipRangesMs.isEmpty()) {
            return false;
        }

        long[] last = cut.skipRangesMs.get(cut.skipRangesMs.size() - 1);

        return last[1] == cut.durationMs && fromMs >= last[0] && fromMs < last[1];
    }

    private String readyText(Cut cut) {
        return getContext().getString(R.string.utubot_cut_ready,
                cut.label != null ? cut.label : getContext().getString(R.string.utubot_cut),
                formatLength(cut.keptMs));
    }

    /**
     * No cut was chosen and the last-used preset has none ready: every ready cut is offered, none applied for the viewer. The
     * one cut is the usual one-press Apply; several are one button each, since silently picking the first is the bug.
     */
    private void offerReadyCuts(List<Cut> cuts) {
        if (cuts.size() == 1) {
            offerReadyCut(cuts.get(0), readyText(cuts.get(0)));
            return;
        }

        AppDialogPresenter dialogPresenter = AppDialogPresenter.instance(getContext());
        PlaybackView player = getPlayer();
        String title = getContext().getString(R.string.utubot_cut_ready_choice);

        if (player == null || dialogPresenter.isDialogShown() || player.isSuggestionsShown()) {
            MessageHelpers.showMessage(getContext(), title);
            return;
        }

        player.showControls(false);

        for (Cut cut : cuts) {
            OptionItem apply = UiOptionItem.from(presetTitle(cut.label != null ? cut.label : getContext().getString(R.string.utubot_cut),
                    cut.keptMs), option -> {
                dialogPresenter.goBack();
                applyReadyCut(cut);
            });
            dialogPresenter.appendSingleButton(apply);
        }

        dialogPresenter.setCloseTimeoutMs(READY_OFFER_MS);
        dialogPresenter.enableTransparent(true);
        dialogPresenter.enableOverlay(true);
        dialogPresenter.enableExpandable(false);
        dialogPresenter.setId(READY_DIALOG_ID);
        dialogPresenter.showDialog(title);
    }

    /**
     * "Director's cut ready: No filler, 12:40" with a one-press Apply. The announcement goes with the offer; a dialog that is
     * already up or the suggestions leave only the plain message, since another UI must not be taken over.
     */
    private void offerReadyCut(Cut cut, String text) {
        AppDialogPresenter dialogPresenter = AppDialogPresenter.instance(getContext());
        PlaybackView player = getPlayer();

        if (player == null || dialogPresenter.isDialogShown() || player.isSuggestionsShown()) {
            MessageHelpers.showMessage(getContext(), text);
            return;
        }

        player.showControls(false);

        OptionItem apply = UiOptionItem.from(getContext().getString(R.string.utubot_cut_apply), option -> {
            dialogPresenter.goBack();
            applyReadyCut(cut);
        });

        dialogPresenter.appendSingleButton(apply);
        dialogPresenter.setCloseTimeoutMs(READY_OFFER_MS);
        dialogPresenter.enableTransparent(true);
        dialogPresenter.enableOverlay(true);
        dialogPresenter.enableExpandable(false);
        dialogPresenter.setId(READY_DIALOG_ID);
        mOfferingCut = cut;
        dialogPresenter.showDialog(text, this::clearReadyOffer);
    }

    /**
     * The Apply offer of the video that plays is gone (pressed, dismissed, or timed out): stop claiming this cut, so the app-wide
     * notice asks again instead of letting the cut fall through the gap between the player's follower and itself.
     */
    private void clearReadyOffer() {
        mOfferingCut = null;
    }

    /**
     * A ready-cuts answer that waited for the engine is offered now: no cut of this video is applied or waiting, so every ready
     * cut gets its one-press button. A chosen cut that took over clears the offer instead.
     */
    private void showReadyOffers() {
        List<Cut> ready = mReadyCuts;
        mReadyCuts = null;

        if (ready == null || mCut != null || mPendingCut != null) {
            return;
        }

        List<Cut> offered = new ArrayList<>();

        for (Cut cut : ready) {
            if (!isApplied(cut) && !isQueued(cut)) {
                offered.add(cut);
            }
        }

        if (!offered.isEmpty()) {
            offerReadyCuts(offered);
        }
    }

    /**
     * The Apply offer of the video that ended is closed at the next video: the cut it carries is not the new video's
     */
    private void dismissReadyOffer() {
        AppDialogPresenter dialogPresenter = AppDialogPresenter.instance(getContext());

        if (dialogPresenter.getId() == READY_DIALOG_ID) {
            dialogPresenter.closeDialog();
        }
    }

    /**
     * Apply pressed on the announcement: the length may still be unknown, so the cut waits like any other pending one. The playback
     * may have changed while the offer was up: the cut is only applied to the video it was built for.
     */
    private void applyReadyCut(Cut cut) {
        Video video = getVideo();

        if (cut == null || !isLivePlayer() || video == null || !Helpers.equals(cut.videoId, video.videoId)) {
            return;
        }

        noteLocalPick(cut);
        rememberCutChoice(cut);
        applyCutWhenPossible(cut);
    }

    /**
     * A cut the viewer already chose (the selection of the open): applied once the length is known, without writing the choice again.
     */
    private void applyCutWhenPossible(Cut cut) {
        mOfferingCut = null;
        mPendingCut = cut;
        startPolling();
        tryApplyPending();
    }

    private void rememberCutChoice(Cut cut) {
        if (cut == null || cut.videoId == null || cut.presetId == null || getContext() == null) {
            return;
        }

        if (UtubotSettings.instance(getContext()).isConfigured()) {
            UtubotManager.instance(getContext()).rememberCutChoice(cut.videoId, cut.presetId);
        }
    }

    /**
     * The player's cut button says which cut is on while one is applied: the cut's name, the position and length in cut time
     * ("3:10 / 5:00 of Highlights") and, when the playback is in a part, the current part (" · part 2 of 7"). The full-video time stays
     * on the player's own clock. It updates every tick as the playback moves, and shows the same snapshot when the video is paused.
     */
    private void refreshCutLabel() {
        Cut cut = mCut;
        PlaybackView player = getPlayer();

        if (player == null || cut == null) {
            return;
        }

        UtubotCutTime.CutPosition position = UtubotCutTime.of(cut, player.getPositionMs());
        String label = cutTimeLabel(cut, position);

        if (!label.equals(mLastCutLabel)) {
            mLastCutLabel = label;
            player.setButtonLabel(R.id.action_utubot_cut, label);
        }
    }

    /**
     * "3:10 / 5:00 of Highlights", plus " · part 2 of 7" when the playback is inside a kept part and there is more than one. The kept
     * length is the cut's own (`kept_ms`), the sum of the parts only when the cut reports none.
     */
    private String cutTimeLabel(Cut cut, UtubotCutTime.CutPosition position) {
        String name = cut.label != null ? cut.label : getContext().getString(R.string.utubot_cut);
        long total = cut.keptMs > 0 ? cut.keptMs : position.totalKeptMs;
        String label = getContext().getString(R.string.utubot_cut_player_time, formatLength(position.cutPositionMs), formatLength(total), name);

        if (position.partIndex > 0 && position.partCount > 1) {
            label += " \u00b7 " + getContext().getString(R.string.utubot_cut_player_part, position.partIndex, position.partCount);
        }

        return label;
    }

    /**
     * The player's cut button with no cut on: the plain "Director's cut…" menu label.
     */
    private void showMenuCutLabel() {
        PlaybackView player = getPlayer();

        if (player == null) {
            return;
        }

        mLastCutLabel = null;
        player.setButtonLabel(R.id.action_utubot_cut, getContext().getString(R.string.utubot_cut_menu));
    }

    /**
     * The player's toggle button reflects the cut's skipping: on while the cut skips, off while the cut-out parts are watchable, and
     * hidden when no cut is applied.
     */
    private void updateCutSkipButton() {
        PlaybackView player = getPlayer();

        if (player == null) {
            return;
        }

        player.setButtonState(R.id.action_utubot_cut_skip, mSkipActive ? PlayerUI.BUTTON_ON : PlayerUI.BUTTON_OFF);
        player.setCutSkipActive(mCut != null);
        updateCutChip(player.isOverlayShown());
    }

    /**
     * The player's one-press cut on/off button: ON while a cut is applied (label "Cut off"), OFF while no cut is applied but the
     * last cut is remembered (label "Cut on"). The button is shown in both states; hidden when neither holds.
     */
    private void updateCutOnButton() {
        PlaybackView player = getPlayer();

        if (player == null) {
            return;
        }

        player.setButtonState(R.id.action_utubot_cut_on, mCut != null ? PlayerUI.BUTTON_ON : PlayerUI.BUTTON_OFF);
        player.setCutOnActive(mCut != null || mLastCut != null);
    }

    /**
     * The hourglass follows the cut: the player recomputes its ending time from the cut when one plays and falls back to the full video
     * when the cut is off, its skipping is off, or the playback is past its last part.
     */
    private void updateEndingTime() {
        PlaybackView player = getPlayer();

        if (player != null) {
            player.updateEndingTime();
        }
    }

    /**
     * The sponsor segments of the video that play, so the cut's jump goes past the ones that would jump after it
     */
    private List<SponsorSegment> activeSponsorSegments() {
        SponsorBlockController sponsorBlock = getController(SponsorBlockController.class);

        return sponsorBlock != null ? sponsorBlock.getActiveSegments() : null;
    }

    private boolean isSponsorSegmentSkipped(String category) {
        SponsorBlockData data = getSponsorBlockData();
        int action = data.getAction(category);

        return action == SponsorBlockData.ACTION_SKIP_ONLY || action == SponsorBlockData.ACTION_SKIP_WITH_TOAST;
    }

    private void stopSkipping() {
        stopPolling();
        mSkipper = null;
        mPendingCut = null;
        clearPendingJump();
        resetJumpPress();
        hideBadge();
    }

    private void clearPendingJump() {
        mPendingJumpMs = -1;
        mPendingJumpFromMs = -1;
    }

    /**
     * The long poll of the player's request ends with the video: not kept running past the close until ready or the cap
     */
    private void stopFollowing() {
        if (getContext() != null) {
            UtubotManager.instance(getContext()).stopFollowingCuts(this);
        }
    }

    private float getSpeed() {
        return getPlayer() != null ? getPlayer().getSpeed() : 1f;
    }

    /**
     * The preset label with the real length of its ready cut: "Highlights in 5 min · 5:02". A cut without a known length
     * (or no cut yet) is just the label.
     */
    public static String presetTitle(String label, long keptMs) {
        String length = formatLength(keptMs);

        return length.isEmpty() ? label : label + " \u00b7 " + length;
    }

    /**
     * "12:40" of a length in milliseconds
     */
    public static String formatLength(long ms) {
        if (ms < 0) {
            return "";
        }

        long seconds = ms / 1000;
        long hours = TimeUnit.SECONDS.toHours(seconds);
        long minutes = TimeUnit.SECONDS.toMinutes(seconds) % TimeUnit.HOURS.toMinutes(1);
        long rest = seconds % TimeUnit.MINUTES.toSeconds(1);

        return hours > 0 ? String.format(Locale.ROOT, "%d:%02d:%02d", hours, minutes, rest)
                : String.format(Locale.ROOT, "%d:%02d", minutes, rest);
    }

    /**
     * One kept part of a cut as the TV parts list shows it: "2:10 - 3:05  The demo"
     */
    public static String formatPart(CutPart part) {
        if (part == null) {
            return "";
        }

        String label = part.label != null ? part.label.trim() : "";

        return formatLength(part.startMs) + " - " + formatLength(part.endMs) + (label.isEmpty() ? "" : "  " + label);
    }

    /**
     * Seek the playing video to the start of a kept part, the way the cut picker jumps when a part is pressed. The cut stays applied
     * (this neither applies nor turns it off), so playback continues from there until the next dropped range: a seek of the user wins
     * and is where the skipper starts again, like any other seek. The seek goes through {@link #seekToKeptPart}, like the double press. A part of a cut for another video (a list card's picker opened while
     * that video plays) does not move the video that plays.
     *
     * @return true when the live player of the video that plays has the cut's video and took the seek
     */
    public boolean jumpToPart(Cut cut, CutPart part) {
        if (part == null || !isPlayingVideo(cut)) {
            return false;
        }

        seekToKeptPart(Math.max(0L, part.startMs), true);
        return true;
    }
}