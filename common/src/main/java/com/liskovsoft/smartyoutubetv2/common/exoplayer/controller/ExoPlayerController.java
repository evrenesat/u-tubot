package com.liskovsoft.smartyoutubetv2.common.exoplayer.controller;

import android.content.Context;
import android.os.Build;
import android.os.Build.VERSION;
import android.os.SystemClock;
import android.view.Surface;

import androidx.annotation.Nullable;

import com.google.android.exoplayer2.C;
import com.google.android.exoplayer2.ExoPlaybackException;
import com.google.android.exoplayer2.Format;
import com.google.android.exoplayer2.video.ColorInfo;
import com.google.android.exoplayer2.PlaybackParameters;
import com.google.android.exoplayer2.Player;
import com.google.android.exoplayer2.PlayerMessage;
import com.google.android.exoplayer2.SimpleExoPlayer;
import com.google.android.exoplayer2.text.TextRenderer;
import com.google.android.exoplayer2.analytics.AnalyticsListener;
import com.google.android.exoplayer2.audio.AudioClockInfo;
import com.google.android.exoplayer2.decoder.DecoderCounters;
import com.google.android.exoplayer2.source.MediaSourceEventListener.LoadEventInfo;
import com.google.android.exoplayer2.source.MediaSourceEventListener.MediaLoadData;
import com.google.android.exoplayer2.source.MediaSource;
import com.google.android.exoplayer2.source.MergingMediaSource;
import com.google.android.exoplayer2.source.SingleSampleMediaSource;
import com.google.android.exoplayer2.upstream.DefaultDataSourceFactory;
import com.google.android.exoplayer2.util.MimeTypes;
import android.net.Uri;
import com.liskovsoft.smartyoutubetv2.common.exoplayer.selector.AudioTrackRoles;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmAudioChoice;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmLinkRefresh;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmPlay;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmStart;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotStreamChoice;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotLinkMeter;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmSubtitles;
import com.liskovsoft.smartyoutubetv2.common.utubot.cache.FilmCache;
import com.liskovsoft.smartyoutubetv2.common.utubot.cache.FilmCacheSession;
import java.io.File;
import com.google.android.exoplayer2.source.TrackGroupArray;
import com.google.android.exoplayer2.trackselection.DefaultTrackSelector;
import com.google.android.exoplayer2.trackselection.TrackSelection;
import com.google.android.exoplayer2.trackselection.TrackSelectionArray;
import com.liskovsoft.mediaserviceinterfaces.data.MediaItemFormatInfo;
import com.liskovsoft.sharedutils.helpers.Helpers;
import com.liskovsoft.sharedutils.helpers.MessageHelpers;
import com.liskovsoft.sharedutils.mylogger.Log;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotAudioState;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotCaptions;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotCaptionsFollower;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotCaptionsOpen;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotManager;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.Captions;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotPlayerLog;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotSettings;
import com.liskovsoft.smartyoutubetv2.common.BuildConfig;
import com.liskovsoft.smartyoutubetv2.common.R;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.diagnostics.FormatAttempts;
import com.liskovsoft.smartyoutubetv2.common.diagnostics.LastState;
import com.liskovsoft.smartyoutubetv2.common.diagnostics.PlaybackHealth;
import com.liskovsoft.smartyoutubetv2.common.diagnostics.PlayerCommands;
import com.liskovsoft.smartyoutubetv2.common.diagnostics.PlayerFailure;
import com.liskovsoft.smartyoutubetv2.common.diagnostics.SilenceDetector;
import com.liskovsoft.smartyoutubetv2.common.diagnostics.VideoStarts;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.listener.PlayerEventListener;
import com.liskovsoft.smartyoutubetv2.common.exoplayer.ExoMediaSourceFactory;
import com.liskovsoft.smartyoutubetv2.common.exoplayer.errors.TrackErrorFixer;
import com.liskovsoft.smartyoutubetv2.common.exoplayer.other.CensoredWords.Range;
import com.liskovsoft.smartyoutubetv2.common.exoplayer.other.FilmBufferPlan;
import com.liskovsoft.smartyoutubetv2.common.exoplayer.other.FrameStepper;
import com.liskovsoft.smartyoutubetv2.common.exoplayer.other.RangeMuter;
import com.liskovsoft.smartyoutubetv2.common.exoplayer.other.VolumeBooster;
import com.liskovsoft.smartyoutubetv2.common.exoplayer.selector.ExoFormatItem;
import com.liskovsoft.smartyoutubetv2.common.exoplayer.selector.FormatItem;
import com.liskovsoft.smartyoutubetv2.common.exoplayer.selector.TrackInfoFormatter2;
import com.liskovsoft.smartyoutubetv2.common.exoplayer.selector.SubtitleTrackLog;
import com.liskovsoft.smartyoutubetv2.common.exoplayer.selector.TrackSelectorManager;
import com.liskovsoft.smartyoutubetv2.common.exoplayer.selector.TrackSelectorUtil;
import com.liskovsoft.smartyoutubetv2.common.exoplayer.selector.track.MediaTrack;
import com.liskovsoft.smartyoutubetv2.common.exoplayer.selector.track.VideoTrack;
import com.liskovsoft.smartyoutubetv2.common.exoplayer.versions.ExoUtils;
import com.liskovsoft.smartyoutubetv2.common.exoplayer.versions.renderer.DebugInfoMediaCodecVideoRenderer;
import com.liskovsoft.smartyoutubetv2.common.prefs.PlayerData;
import com.liskovsoft.smartyoutubetv2.common.prefs.PlayerTweaksData;
import com.liskovsoft.smartyoutubetv2.common.utils.Utils;

import org.json.JSONArray;

import java.io.InputStream;
import java.lang.ref.WeakReference;
import java.util.ArrayList;
import java.util.List;
import java.util.Set;

public class ExoPlayerController implements Player.EventListener {
    private static final String TAG = ExoPlayerController.class.getSimpleName();
    /**
     * How many subtitles from the internet the open source carries: the ones picked last, so a title whose viewer tries several does
     * not keep every file of it in memory (UTB-1247).
     */
    private static final int FILM_SUBTITLE_LIMIT = 4;
    private final Context mContext;
    private final ExoMediaSourceFactory mMediaSourceFactory;
    private boolean mUtubotCaptionsSelectPending;
    /**
     * The video was opened from a Processed tile (see UtubotCaptionsOpen): its HQ track is selected whatever the automatic setting says
     * for this playback.
     */
    private boolean mUtubotCaptionsSelectRequested;
    /**
     * What was opened before the HQ captions were merged in, to open it again with them when they come while it plays. Null for the
     * sources the captions are not merged into.
     */
    @Nullable
    private MediaSource mUtubotBaseSource;
    /** The film's own source, before a subtitle from the internet is merged in */
    private MediaSource mFilmBaseSource;
    /**
     * The subtitles from the internet the open source carries, oldest first. Switching between them is a track selection: opening the
     * source again drops its buffer, which is the stall of a subtitle switch on the TV (UTB-1247).
     */
    private final List<FilmSubtitle> mFilmAttached = new ArrayList<>();
    /** The subtitle the film carries: its own pick when its file is on the TV, else what the viewer chose while it played */
    private FilmSubtitle mFilmSubtitle;
    private String mFilmSelectPendingId;
    /**
     * The timing of the subtitle the film carries now (its sync and its delay in one offset, and the sync's scale): the text renderer
     * looks every cue up at (position - offset) / scale while it is selected, so a new delay or sync is a message and not a new file.
     * The identity is the default, and a change of the pick starts from it again.
     */
    private long mFilmTimingOffsetMs;
    private double mFilmTimingScale = 1;
    /** The map the renderer was last told to apply (the identity is its default): a sync sends only a change of it */
    private long mFilmTimingSentOffsetMs;
    private double mFilmTimingSentScale = 1;
    /**
     * Of the player set (see {@link #setTextRenderer}): the text renderer the timing map goes to, null when the view did not pass one
     */
    @Nullable
    private PlayerMessage.Target mTextRenderer;
    private boolean mUtubotCaptionsAttached;
    private boolean mUtubotCaptionsEnabled = true;
    private final UtubotCaptionsFollower.Listener mUtubotCaptionsListener = this::onUtubotCaptionsReady;
    private final TrackSelectorManager mTrackSelectorManager;
    private final TrackInfoFormatter2 mTrackFormatter;
    private final TrackErrorFixer mTrackErrorFixer;
    private final FrameStepper mFrameStepper;
    private final RangeMuter mRangeMuter;
    private boolean mOnSourceChanged;
    /** The film's remembered audio track is put back once, when the tracks of the source are known */
    private boolean mFilmAudioRestorePending;
    private WeakReference<Video> mVideo;
    private final PlayerEventListener mEventListener;
    private SimpleExoPlayer mPlayer;
    private PlayerView mPlayerView;
    private VolumeBooster mVolumeBooster;
    private boolean mIsEnded;
    private Runnable mOnVideoLoaded;
    // The volume set, kept while the range muter has the sound off
    private float mVolume = 1f;
    private boolean mIsMuted;
    private final PlaybackHealth mHealth = new PlaybackHealth();
    @Nullable
    private AudioClockInfo mAudioClockInfo;
    private final Runnable mHealthCheck = this::checkHealth;
    /**
     * It played since the player was prepared with its source: playing again is a resume (see PlaybackHealth#onResumed), not the start
     */
    private boolean mHasPlayedSource;
    /**
     * The video has a surface to be shown on. Without one (e.g. the sound plays on in the background) no frame is rendered.
     */
    private boolean mHasSurface;
    /**
     * The source has rendered a frame, and the first play of that source was delivered. A seek before the first frame is kept
     * as a pending position and applied after the frame (and after the first play's listeners, so a resume and a cut's jump
     * become one seek instead of flushing a decoder that has not produced output yet).
     */
    private boolean mHasRenderedFirstFrame;
    private boolean mOnPlayDelivered;
    private boolean mHasPendingSeek;
    private long mPendingSeekMs;
    /**
     * Of the player set (see setVideoRenderer): the frames it decoded to reach a position
     */
    @Nullable
    private DebugInfoMediaCodecVideoRenderer mVideoRenderer;
    /**
     * How the formats tried do (see FormatAttempts): a frame shown means the video works, plus the decoders, the frames dropped
     * and the throughput of the segments
     */
    private final AnalyticsListener mDiagnosticsListener = new AnalyticsListener() {
        @Override
        public void onRenderedFirstFrame(EventTime eventTime, @Nullable Surface surface) {
            FormatAttempts.onVideoRendered();
            VideoStarts.onFirstFrame(getFirstFrame());
            mHasRenderedFirstFrame = true;
            Video video = getVideo();

            if (video != null && video.isFilm()) {
                UtubotFilmStart.phase(UtubotFilmStart.PHASE_FIRST_FRAME);
            }

            if (mOnPlayDelivered) {
                applyPendingSeek();
            }
        }

        @Override
        public void onSurfaceSizeChanged(EventTime eventTime, int width, int height) {
            // 0x0 is none. A surface of a size not known yet is -1x-1.
            mHasSurface = width != 0 || height != 0;
        }

        @Override
        public void onDecoderInitialized(EventTime eventTime, int trackType, String decoderName, long initializationDurationMs) {
            if (trackType == C.TRACK_TYPE_VIDEO || trackType == C.TRACK_TYPE_AUDIO) {
                UtubotPlayerLog.event("player.decoder", (trackType == C.TRACK_TYPE_VIDEO ? "video " : "audio ") + decoderName);
                FormatAttempts.onDecoder(trackType == C.TRACK_TYPE_VIDEO, decoderName);
                VideoStarts.onDecoder(trackType == C.TRACK_TYPE_VIDEO, decoderName, initializationDurationMs);
            }
        }

        /**
         * What the film's file really opened as, so a wrong picture can be traced to the stream or to the TV
         */
        @Override
        public void onDecoderInputFormatChanged(EventTime eventTime, int trackType, Format format) {
            Video video = getVideo();

            if (trackType == C.TRACK_TYPE_VIDEO && UtubotPlayerLog.isEnabled()) {
                UtubotPlayerLog.event("player.format", format.sampleMimeType + " " + format.codecs + " " + format.width + "x" + format.height);
            }

            if (trackType == C.TRACK_TYPE_VIDEO && video != null && video.isFilm()) {
                if (format.frameRate != Format.NO_VALUE) {
                    video.film.setStreamFps(format.frameRate); // the backend rejects subtitles timed for another frame rate
                }

                ColorInfo color = format.colorInfo;
                Log.i(TAG, "Film video format: mime=" + format.sampleMimeType + " codecs=" + format.codecs + " size=" + format.width + "x"
                        + format.height + " colorSpace=" + (color == null ? "unset" : color.colorSpace) + " colorTransfer="
                        + (color == null ? "unset" : color.colorTransfer) + " colorRange=" + (color == null ? "unset" : color.colorRange));
            }
        }

        @Override
        public void onDroppedVideoFrames(EventTime eventTime, int droppedFrames, long elapsedMs) {
            FormatAttempts.onDroppedFrames(droppedFrames);
        }

        @Override
        public void onLoadStarted(EventTime eventTime, LoadEventInfo loadEventInfo, MediaLoadData mediaLoadData) {
            // Asked of, here: one that never answers has a server too. Not the subtitles': their server isn't the video's.
            if (isTimedLoad(mediaLoadData) && (isVideoLoad(mediaLoadData) || mediaLoadData.trackType == C.TRACK_TYPE_AUDIO)) {
                FormatAttempts.onRequest(loadEventInfo.uri != null ? loadEventInfo.uri.getHost() : null);
            }

            if (isTimedLoad(mediaLoadData)) {
                VideoStarts.onLoadStarted(mediaLoadData.dataType == C.DATA_TYPE_MEDIA_INITIALIZATION, isVideoLoad(mediaLoadData),
                        mediaLoadData.trackType == C.TRACK_TYPE_AUDIO, loadEventInfo.elapsedRealtimeMs);
            }
        }

        @Override
        public void onLoadCompleted(EventTime eventTime, LoadEventInfo loadEventInfo, MediaLoadData mediaLoadData) {
            if (mediaLoadData.dataType == C.DATA_TYPE_MEDIA) {
                FormatAttempts.onLoad(loadEventInfo.bytesLoaded, loadEventInfo.loadDurationMs, isVideoLoad(mediaLoadData),
                        mediaLoadData.trackType == C.TRACK_TYPE_AUDIO, mediaLoadData.mediaEndTimeMs);

                if (feedsLinkMeter(getVideo(), mediaLoadData)) {
                    UtubotLinkMeter.onLoad(mContext, loadEventInfo.bytesLoaded, loadEventInfo.loadDurationMs);
                }
            }

            if (isTimedLoad(mediaLoadData)) {
                VideoStarts.onLoad(mediaLoadData.dataType == C.DATA_TYPE_MEDIA_INITIALIZATION, isVideoLoad(mediaLoadData),
                        mediaLoadData.trackType == C.TRACK_TYPE_AUDIO, loadEventInfo.elapsedRealtimeMs - loadEventInfo.loadDurationMs,
                        loadEventInfo.elapsedRealtimeMs, loadEventInfo.bytesLoaded);
            }
        }

        /**
         * A segment of the media or its initialization (see VideoStarts)
         */
        private boolean isTimedLoad(MediaLoadData mediaLoadData) {
            return mediaLoadData.dataType == C.DATA_TYPE_MEDIA || mediaLoadData.dataType == C.DATA_TYPE_MEDIA_INITIALIZATION;
        }
    };

    /**
     * A media load whose speed tells the link: video or audio, not a subtitle, and not a progressive film (its speed is the film's
     * bitrate, not the link's)
     */
    static boolean feedsLinkMeter(@Nullable Video video, MediaLoadData mediaLoadData) {
        return mediaLoadData.dataType == C.DATA_TYPE_MEDIA && (video == null || !video.isFilm())
                && (isVideoLoad(mediaLoadData) || mediaLoadData.trackType == C.TRACK_TYPE_AUDIO);
    }

    /**
     * Muxed (e.g. the URL list's) is video too
     */
    private static boolean isVideoLoad(MediaLoadData mediaLoadData) {
        return mediaLoadData.trackType == C.TRACK_TYPE_VIDEO || mediaLoadData.trackType == C.TRACK_TYPE_DEFAULT;
    }

    public ExoPlayerController(Context context, PlayerEventListener eventListener) {
        PlayerTweaksData playerTweaksData = PlayerTweaksData.instance(context);
        mContext = context.getApplicationContext();
        mMediaSourceFactory = new ExoMediaSourceFactory(context);
        mTrackSelectorManager = new TrackSelectorManager(context);
        mTrackFormatter = new TrackInfoFormatter2();
        mTrackFormatter.enableBitrate(PlayerTweaksData.instance(context).isQualityInfoBitrateEnabled());
        mTrackErrorFixer = new TrackErrorFixer(mTrackSelectorManager);
        mTrackErrorFixer.setOnHttpError(this::onHttpError);
        mFrameStepper = new FrameStepper(this::onFramePositionChanged);
        mRangeMuter = new RangeMuter(this::onMuteChanged);

        mMediaSourceFactory.setTrackErrorFixer(mTrackErrorFixer);
        mEventListener = eventListener;
        
        applyShield720pFix();
        VideoTrack.sIsAltPresetsEnabled = playerTweaksData.isAltPresetsEnabled();
        MediaTrack.setAvcOverVp9Preferred(playerTweaksData.isAvcOverVp9Preferred());
        TrackSelectorUtil.setVoiceBoostMark(context.getString(R.string.audio_voice_boost));
        AudioTrackRoles.setMarks(context.getString(R.string.audio_commentary), context.getString(R.string.audio_description));
    }

    /**
     * To the player failure log: ExoPlayer retries the segment, a fatal one comes again as an engine error
     */
    private void onHttpError(int responseCode, String track, @Nullable Format failed, boolean switched) {
        PlayerFailure failure = PlayerFailure.create(mContext, PlayerFailure.KIND_TRACK_LOAD_ERROR)
                .video(getVideo())
                .http(responseCode, track, failed);

        if (mPlayer != null) {
            failure.position(mPlayer.getCurrentPosition(), mPlayer.getDuration());
        }

        if (switched) {
            failure.action("select_other_codec");

            // Given up on: ExoPlayer retries the segments of one it hasn't
            if (!"other".equals(track)) {
                FormatAttempts.onStreamFailed("video".equals(track));
            }
        }

        failure.record();
    }

    /**
     * The failures that throw no error (see PlaybackHealth): the video never shows or freezes, frames drop, it stalls again and
     * again, the sound is silent
     */
    private void checkHealth() {
        if (mPlayer == null) {
            return;
        }

        try {
            PlaybackHealth.Sample sample = new PlaybackHealth.Sample();
            sample.nowMs = SystemClock.elapsedRealtime();
            sample.attempt = FormatAttempts.getAttemptId();
            sample.videoId = FormatAttempts.getVideoId();
            sample.isPlaying = mPlayer.getPlayWhenReady() && mPlayer.getPlaybackState() == Player.STATE_READY;
            sample.positionMs = mPlayer.getCurrentPosition();
            // Not shown, the video isn't checked
            sample.hasVideo = mPlayer.getVideoFormat() != null && mHasSurface;
            sample.hasAudio = mPlayer.getAudioFormat() != null;
            sample.isMuted = mIsMuted || mPlayer.getVolume() == 0;
            sample.silentMs = SilenceDetector.getSilentMs();
            sample.soundBuffers = SilenceDetector.getSoundBuffers();
            sample.stalls = FormatAttempts.getStalls();
            sample.stallMs = FormatAttempts.getStallMs();
            sample.playedMs = FormatAttempts.getPlayedMs();

            if (mAudioClockInfo != null) {
                sample.audioTimestampState = mAudioClockInfo.timestampState;
                sample.audioPlayheadMs = mAudioClockInfo.playheadMs;
                sample.audioLatencyMs = mAudioClockInfo.latencyMs;
                sample.audioLongestHoldMs = mAudioClockInfo.longestHoldMs;
                sample.audioTotalFramesMismatches = mAudioClockInfo.totalFramesMismatches;
                sample.audioTotalClockMismatches = mAudioClockInfo.totalClockMismatches;
                sample.audioTotalHoldReleases = mAudioClockInfo.totalHoldReleases;
            }

            DecoderCounters counters = mPlayer.getVideoDecoderCounters();

            if (counters != null) {
                counters.ensureUpdated();

                // Unknown, not none: a tunneled decoder that doesn't report each frame it shows (see isRenderedCountKnown)
                if (mVideoRenderer == null || mVideoRenderer.isRenderedCountKnown()) {
                    sample.renderedFrames = counters.renderedOutputBufferCount;
                    sample.droppedFrames = counters.droppedBufferCount;
                    sample.droppedToKeyframes = counters.droppedToKeyframeCount;
                }

                sample.inputBuffers = counters.inputBufferCount;
            }

            // The renderer goes on with the same video when only the audio is switched: its first frame isn't rendered again.
            // Its counters start over each time it's enabled, so frames rendered are of the format tried.
            if (sample.hasVideo && sample.renderedFrames > 0 && !FormatAttempts.isVideoRendered()) {
                FormatAttempts.onVideoRendered();
            }

            sample.isVideoRendered = FormatAttempts.isVideoRendered();

            for (String kind : mHealth.onSample(sample)) {
                recordHealthFailure(kind, sample);
            }

            long soundBackMs = mHealth.takeSoundBackMs();

            if (soundBackMs >= 0) {
                FormatAttempts.onSoundBack(soundBackMs);
            }

            onStartFrames(mHealth.takeStartFrames());
            // For an app exit to tell (see AppExits)
            LastState.onPlayer(mContext, true, sample.isPlaying);
        } catch (RuntimeException e) {
            Log.e(TAG, "Can't check the playback: " + e.getMessage());
        } finally {
            if (mPlayer != null) {
                Utils.postDelayed(mHealthCheck, mHealth.getTickMs());
            }
        }
    }

    private void recordHealthFailure(String kind, PlaybackHealth.Sample sample) {
        PlayerFailure failure = PlayerFailure.create(mContext, kind)
                .video(getVideo())
                .position(sample.positionMs, mPlayer.getDuration())
                .formats(getVideoFormat(), getAudioFormat())
                .source(FormatAttempts.getClient(), FormatAttempts.getProtocol())
                .detail("renderedFrames", sample.renderedFrames)
                .detail("droppedFrames", sample.droppedFrames)
                .detail("droppedToKeyframes", sample.droppedToKeyframes)
                .detail("inputBuffers", sample.inputBuffers)
                .detail("bufferedMs", mPlayer.getBufferedPosition() - sample.positionMs)
                .detail("silentMs", sample.silentMs)
                .detail("stalls", sample.stalls)
                .detail("stallMs", sample.stallMs)
                .detail("playedMs", sample.playedMs);

        if (PlaybackHealth.KIND_START_FROZEN.equals(kind)) {
            failure.detail("frozenMs", mHealth.getStartFrozenMs());
            failure.detail("clockStill", mHealth.isStartClockStill());
        }

        if (PlaybackHealth.KIND_START_FROZEN.equals(kind) || PlaybackHealth.KIND_FRAME_DROPS.equals(kind)) {
            JSONArray trail = toJson(mHealth.getStartTrail());

            if (trail.length() > 0) {
                failure.detail("startTrail", trail);
            }

            // Past the start too: the audio clock starts over after a seek, a pause or buffering
            JSONArray resumeTrail = toJson(mHealth.getResumeTrail());

            if (resumeTrail.length() > 0) {
                failure.detail("resumeTrail", resumeTrail);
                failure.detail("resumedBy", mHealth.getResumedBy());
            }

            if (mAudioClockInfo != null) {
                failure.detail("audioFramesMismatches", mAudioClockInfo.framesMismatches);
                failure.detail("audioClockMismatches", mAudioClockInfo.clockMismatches);
                failure.detail("audioBadLatencies", mAudioClockInfo.badLatencies);
                failure.detail("audioHoldReleases", mAudioClockInfo.holdReleases);
                failure.detail("audioLongestHoldMs", mAudioClockInfo.longestHoldMs);
            }
        }

        // The stream that didn't work: frame drops and stalls play, worse
        if (PlaybackHealth.KIND_NO_VIDEO.equals(kind) || PlaybackHealth.KIND_VIDEO_FROZEN.equals(kind)) {
            FormatAttempts.onStreamFailed(true);
        } else if (PlaybackHealth.KIND_AUDIO_SILENT.equals(kind) && PlaybackHealth.isSilentFromStart(sample)) {
            FormatAttempts.onStreamFailed(false);
        }

        failure.record();
    }

    /**
     * The first play since the source was prepared is the start. Past it, a play is after a seek, a pause or buffering: its audio
     * clock started over, the seconds from here are sampled closely as the start's are.
     */
    private void onHealthPlaying() {
        if (!mHasPlayedSource) {
            mHasPlayedSource = true;
            mHealth.onStarted();
            return;
        }

        mHealth.onResumed(SystemClock.elapsedRealtime());

        if (mPlayer != null) {
            // Where it is as it plays again: the trail's first sample
            Utils.removeCallbacks(mHealthCheck);
            Utils.postDelayed(mHealthCheck, 0);
        }
    }

    private static void onStartFrames(@Nullable PlaybackHealth.StartFrames frames) {
        if (frames != null) {
            VideoStarts.onFrames(frames);
        }
    }

    private static JSONArray toJson(List<long[]> rows) {
        JSONArray result = new JSONArray();

        for (long[] row : rows) {
            JSONArray item = new JSONArray();

            for (long value : row) {
                item.put(value);
            }

            result.put(item);
        }

        return result;
    }

    private void applyShield720pFix() {
        PlayerData playerData = PlayerData.instance(mContext);
        mTrackSelectorManager.selectTrack(FormatItem.toMediaTrack(playerData.getFormat(FormatItem.TYPE_VIDEO)));
        mTrackSelectorManager.selectTrack(FormatItem.toMediaTrack(playerData.getFormat(FormatItem.TYPE_AUDIO)));
        mTrackSelectorManager.selectTrack(FormatItem.toMediaTrack(playerData.getFormat(FormatItem.TYPE_SUBTITLE)));
    }

    public void openSabr(MediaItemFormatInfo formatInfo) {
        MediaSource mediaSource = mMediaSourceFactory.fromSabrFormatInfo(formatInfo);
        openMediaSource(mediaSource);
    }

    public void openDash(MediaItemFormatInfo formatInfo) {
        MediaSource mediaSource = mMediaSourceFactory.fromDashFormatInfo(formatInfo);
        openMediaSource(mediaSource);
    }

    public void openDash(InputStream dashManifest) {
        MediaSource mediaSource = mMediaSourceFactory.fromDashManifest(dashManifest);
        openMediaSource(mediaSource);
    }

    public void openDashUrl(String dashManifestUrl) {
        MediaSource mediaSource = mMediaSourceFactory.fromDashManifestUrl(dashManifestUrl);
        openMediaSource(mediaSource);
    }

    public void openHlsUrl(String hlsPlaylistUrl) {
        MediaSource mediaSource = mMediaSourceFactory.fromHlsPlaylist(hlsPlaylistUrl);
        openMediaSource(mediaSource);
    }

    public void openUrlList(List<String> urlList) {
        MediaSource mediaSource = mMediaSourceFactory.fromUrlList(urlList);
        openMediaSource(mediaSource);
    }

    /**
     * The subtitle a film carries from its first source: the one its file is on the TV already for — the viewer's pick, or the subtitle
     * this release ended up with last time in the language the account asks now (see {@link UtubotFilmSubtitles#carriedChoice}). Null for
     * any other video, and for a subtitle whose file is not there: it is fetched while the film plays and then merged in, which opens the
     * source once more (UTB-1247). Null too while the account default is off: no title's subtitle is carried then (UTB-1319).
     */
    @Nullable
    private UtubotFilmSubtitles.Choice rememberedFilmSubtitleChoice(@Nullable Video video) {
        if (video == null || !video.isFilm() || mContext == null) {
            return null;
        }

        UtubotFilmSubtitles.Choice choice = UtubotFilmSubtitles.carriedChoice(mContext, video.film,
                PlayerData.instance(mContext).getSubtitleLanguage());

        if (choice == null) {
            return null;
        }

        File file = UtubotFilmSubtitles.file(mContext, video.film.videoId(), choice);

        return file.isFile() ? choice : null;
    }

    /**
     * A single progressive stream (a Real-Debrid direct link, a muxed MP4/MKV): one extractor source, next to {@link #openUrlList}. The
     * codec check reads what decoder ExoPlayer picks from it (FormatAttempts, PlaybackHealth).
     */
    public void openProgressiveUrl(String url) {
        if (url == null || url.isEmpty()) {
            UtubotPlayerLog.event("player.open.refused", "no stream address");
            mEventListener.onEngineError(ExoPlaybackException.TYPE_SOURCE, -1, new IllegalArgumentException("No stream address"));
            return;
        }

        Video video = getVideo();
        UtubotFilmPlay film = video != null ? video.film : null;
        UtubotFilmStart.begin(film != null ? UtubotFilmStart.describe(film) : null);
        // The disk cache of films, when it is on and ready (see FilmCache); else the stream is read as before
        MediaSource mediaSource = mMediaSourceFactory.fromProgressiveUrl(url,
                film != null ? upstream -> FilmCache.instance(mContext).open(film, upstream, new UtubotFilmLinkRefresh(film, UtubotSettings.instance(mContext))) : null);
        mFilmBaseSource = mediaSource;
        mFilmSelectPendingId = null;
        mFilmAttached.clear();
        FilmSubtitle subtitle = mFilmSubtitle;
        boolean carriesSubtitle = false;

        if (subtitle != null && subtitle.file.isFile()) { // the one the viewer picked for this title (see UtubotFilmSubtitlesController)
            attachFilmSubtitle(mFilmAttached, subtitle, FILM_SUBTITLE_LIMIT);
            mediaSource = withFilmSubtitles(mediaSource, mFilmAttached);
            mFilmSelectPendingId = subtitle.format.id;
            carriesSubtitle = true;
        } else {
            mFilmSubtitle = null;
        }

        UtubotFilmStart.carriedSubtitle(carriesSubtitle);
        openMediaSource(mediaSource, carriesSubtitle);
    }

    /** One subtitle from the internet as the player carries it: its file and the text track built from it */
    static final class FilmSubtitle {
        final File file;
        /** The id of its track, so the selector picks it by id and not by the language it shares with a track of the file */
        final String id;
        final Format format;

        FilmSubtitle(File file, String id, Format format) {
            this.file = file;
            this.id = id;
            this.format = format;
        }

        static FilmSubtitle of(File file, String subtitleId, String lang) {
            String trackId = UtubotFilmSubtitles.TRACK_PREFIX + subtitleId;

            return new FilmSubtitle(file, trackId, Format.createTextSampleFormat(trackId, MimeTypes.TEXT_VTT, Format.NO_VALUE,
                    lang == null || lang.isEmpty() ? null : lang));
        }
    }

    /** The same subtitle file and track as the one attached: opening the source again would drop the buffer for nothing */
    public static boolean isFilmSubtitleAttached(@Nullable File attachedFile, @Nullable String attachedId, @Nullable File nextFile,
                                                 @Nullable String nextId) {
        return attachedFile != null && nextFile != null && attachedId != null
                && attachedId.equals(nextId) && attachedFile.equals(nextFile);
    }

    /** The subtitle of the list that is the same file and track, null when the open source does not carry it */
    @Nullable
    static FilmSubtitle findFilmSubtitle(List<FilmSubtitle> attached, @Nullable File file, @Nullable String id) {
        for (FilmSubtitle subtitle : attached) {
            if (isFilmSubtitleAttached(file, id, subtitle.file, subtitle.id)) {
                return subtitle;
            }
        }

        return null;
    }

    /**
     * Puts {@code subtitle} at the end of the list of the subtitles the open source carries: it takes the place of the same track with
     * another file (the source carries one file per track), and past {@code limit}, the oldest one goes.
     */
    static void attachFilmSubtitle(List<FilmSubtitle> attached, FilmSubtitle subtitle, int limit) {
        for (int i = attached.size() - 1; i >= 0; i--) {
            if (attached.get(i).id.equals(subtitle.id)) {
                attached.remove(i);
            }
        }

        attached.add(subtitle);

        while (attached.size() > limit) {
            attached.remove(0);
        }
    }

    /** The film's source with the subtitles from the internet merged in as text tracks next to the ones of the file */
    private MediaSource withFilmSubtitles(MediaSource base, List<FilmSubtitle> subtitles) {
        MediaSource[] sources = new MediaSource[subtitles.size() + 1];
        sources[0] = base;

        for (int i = 0; i < subtitles.size(); i++) {
            FilmSubtitle subtitle = subtitles.get(i);
            sources[i + 1] = new SingleSampleMediaSource.Factory(new DefaultDataSourceFactory(mContext, "utubot"))
                    .createMediaSource(Uri.fromFile(subtitle.file), subtitle.format, C.TIME_UNSET);
        }

        return new MergingMediaSource(sources);
    }

    /**
     * Whether an open source is a merged live source (a video stream next to an audio one). The track selector drops every track
     * without a codec and a bitrate there, which a text track has none of, so a film's source with subtitles merged in is not one
     * (UTB-1247).
     */
    static boolean isMergedLiveSource(@Nullable MediaSource mediaSource, boolean textMerge) {
        return mediaSource instanceof MergingMediaSource && !textMerge;
    }

    /**
     * A film's subtitle from the internet: merged with the file's source as a text track and selected. The file is always the plain
     * file of the subtitle — its delay and its sync are the renderer's timing map (see {@link #setFilmSubtitleTiming}), never a retimed
     * copy. A subtitle the open source already carries is only selected; a file that is not there yet is fetched in the background and
     * the source is opened once more with every subtitle it carries, at the same position (the way the HQ captions of a video are added
     * while it plays). Opening the source again drops its buffer, so it happens only for a file the source does not carry yet (UTB-1247).
     */
    public void setFilmSubtitle(@Nullable File file, String id, String lang) {
        setFilmSubtitlePick(file == null ? null : FilmSubtitle.of(file, id, lang));

        if (mPlayer == null || mFilmBaseSource == null || mPlayer.getPlaybackState() == Player.STATE_IDLE) {
            return;
        }

        FilmSubtitle subtitle = mFilmSubtitle;

        if (subtitle == null) {
            // Another track is the pick now (one of the file's, or none): the source stays as it is and keeps carrying what it has,
            // so a subtitle from the internet is one selection away again. Its words go off when its track is the one selected.
            // A pick that is not from the internet drops a pending selection, so the next prepare that changes the tracks (a quality
            // switch, an audio-track switch, a retry) does not put the old internet subtitle back over it.
            mFilmSelectPendingId = null;

            if (isFilmSubtitleSelected()) {
                selectFormat(FormatItem.SUBTITLE_NONE);
            }

            UtubotFilmStart.subtitle(false, lang + " off");
            syncFilmSubtitleTiming(); // the pick is not from the internet: the renderer's map goes back to the identity

            return;
        }

        mFilmSelectPendingId = subtitle.format.id;

        if (findFilmSubtitle(mFilmAttached, file, subtitle.id) == null) {
            attachFilmSubtitle(mFilmAttached, subtitle, FILM_SUBTITLE_LIMIT);
            mTrackSelectorManager.invalidate();
            mPlayer.prepare(withFilmSubtitles(mFilmBaseSource, mFilmAttached), false, false);
            UtubotFilmStart.subtitle(true, lang);

            return; // selected when the source announces its tracks (onTracksChanged)
        }

        UtubotFilmStart.subtitle(false, lang);
        selectFilmSubtitle();
    }

    /**
     * The internet subtitle the film carries now. A change of the pick (another subtitle, a track of the file, off, another video)
     * starts the timing from the identity: what was kept for the pick before belongs to it, not to the new one.
     */
    private void setFilmSubtitlePick(@Nullable FilmSubtitle pick) {
        FilmSubtitle previous = mFilmSubtitle;
        mFilmSubtitle = pick;

        if ((previous == null) != (pick == null) || (previous != null && pick != null && !previous.id.equals(pick.id))) {
            mFilmTimingOffsetMs = 0;
            mFilmTimingScale = 1;
        }
    }

    /**
     * The timing of the subtitle from the internet the film carries now: every cue is looked up at (position - offsetMs) / scale by
     * the text renderer (see {@link TextRenderer#MSG_SET_TIMING_MAP}), so a new delay or a new sync is a message to the renderer and
     * not a new file of the track. The map is the identity for any other track (see {@link #syncFilmSubtitleTiming}).
     */
    public void setFilmSubtitleTiming(long offsetMs, double scale) {
        mFilmTimingOffsetMs = offsetMs;
        mFilmTimingScale = scale > 0 ? scale : 1;
        syncFilmSubtitleTiming();
    }

    /**
     * Puts the renderer's map to the timing of the subtitle selected now: the one kept for it when a subtitle from the internet is the
     * selection (its track is the pick's), the identity for any other track — a track of the file, off, another video. The tracks
     * change re-prepare the source (a quality switch, an audio-track switch, a retry), so the selection is read again there and the
     * map is put back when the subtitle is the one selected.
     */
    private void syncFilmSubtitleTiming() {
        FilmSubtitle subtitle = mFilmSubtitle;
        FormatItem selected = getSubtitleFormat();
        String selectedId = selected != null ? selected.getFormatId() : null;
        boolean applies = subtitle != null && subtitle.id != null && subtitle.id.equals(selectedId);
        long offsetMs = applies ? mFilmTimingOffsetMs : 0;
        double scale = applies ? mFilmTimingScale : 1;

        if (offsetMs == mFilmTimingSentOffsetMs && scale == mFilmTimingSentScale) {
            return; // the renderer already has this map
        }

        if (mPlayer == null || mTextRenderer == null) {
            return; // no renderer to put it on: the next sync sends it (a fresh renderer starts at the identity)
        }

        mPlayer.createMessage(mTextRenderer)
                .setType(TextRenderer.MSG_SET_TIMING_MAP)
                .setPayload(new double[]{offsetMs * 1000, scale})
                .send();
        mFilmTimingSentOffsetMs = offsetMs;
        mFilmTimingSentScale = scale;
    }

    /** Whether the track selected now is one of the subtitles from the internet */
    private boolean isFilmSubtitleSelected() {
        FormatItem selected = getSubtitleFormat();

        return selected != null && selected.getFormatId() != null && selected.getFormatId().startsWith(UtubotFilmSubtitles.TRACK_PREFIX);
    }

    /**
     * Selects the subtitle from the internet once the tracks of the source with it are there
     */
    private void selectFilmSubtitle() {
        if (mFilmSelectPendingId == null) {
            return;
        }

        mTrackSelectorManager.invalidateSubtitles();
        Set<MediaTrack> subtitleTracks = mTrackSelectorManager.getSubtitleTracks();

        if (subtitleTracks == null) {
            return;
        }

        for (MediaTrack track : subtitleTracks) {
            if (track.format != null && mFilmSelectPendingId.equals(track.format.id)) {
                mFilmSelectPendingId = null;
                mTrackSelectorManager.selectTrack(track);
                mEventListener.onTrackSelected(ExoFormatItem.from(track));
                return;
            }
        }
    }

    public void openMerged(MediaItemFormatInfo formatInfo, String hlsPlaylistUrl) {
        MediaSource dashMediaSource = mMediaSourceFactory.fromDashFormatInfo(formatInfo);
        MediaSource hlsMediaSource = mMediaSourceFactory.fromHlsPlaylist(hlsPlaylistUrl);
        openMediaSource(new MergingMediaSource(dashMediaSource, hlsMediaSource));
    }

    public void openMerged(InputStream dashManifest, String hlsPlaylistUrl) {
        MediaSource dashMediaSource = mMediaSourceFactory.fromDashManifest(dashManifest);
        MediaSource hlsMediaSource = mMediaSourceFactory.fromHlsPlaylist(hlsPlaylistUrl);
        openMediaSource(new MergingMediaSource(dashMediaSource, hlsMediaSource));
    }

    /**
     * A film's average bitrate (its size over its running time, bits per second); the running time is the default (2 h, 45 min for an
     * episode) until the length is learned. 0 for any other video
     */
    static long filmBitsPerS(@Nullable Video video) {
        UtubotFilmPlay film = video != null && video.isFilm() ? video.film : null;

        if (film == null || film.sizeBytes <= 0) {
            return 0;
        }

        long seconds = UtubotStreamChoice.runningSecondsFor(film.releaseDurationMs(), film.isSeries());

        return seconds > 0 ? film.sizeBytes * 8 / seconds : 0;
    }

    private void openMediaSource(MediaSource mediaSource) {
        openMediaSource(mediaSource, false);
    }

    /**
     * @param textMerge whether {@code mediaSource} is the film's own source with subtitles from the internet merged in. The track
     * selector's merged-source rule drops every track without a codec and a bitrate, which a text track has none of (see
     * {@link #attachUtubotCaptions}), so such a merge must not look like a merged live source: its subtitle tracks would disappear
     * from the picker and could not be selected (UTB-1247).
     */
    private void openMediaSource(MediaSource mediaSource, boolean textMerge) {
        if (mPlayer == null) { // released (the view is gone, or the engine failed): nothing to open it with
            UtubotPlayerLog.event("player.open.refused", "no player");
            return;
        }

        Video video = getVideo();

        if (UtubotPlayerLog.isEnabled()) {
            UtubotPlayerLog.event("player.open", (video != null && video.isFilm() ? "film " : "video ") + mediaSource.getClass().getSimpleName());
        }
        UtubotAudioState.log(mContext, UtubotAudioState.MOMENT_PLAYER_OPEN);

        FilmBufferPlan.setFilmBitsPerS(filmBitsPerS(getVideo()));
        FilmBufferPlan.setLevel(UtubotSettings.instance(mContext).getFilmBuffer());
        mFrameStepper.reset();
        mRangeMuter.reset();
        resetPlayerState(); // fixes occasional video artifacts and problems with quality switching
        setQualityInfo("");

        boolean isMerged = isMergedLiveSource(mediaSource, textMerge);
        mediaSource = attachUtubotCaptions(mediaSource);
        mTrackSelectorManager.setMergedSource(isMerged);
        mTrackSelectorManager.invalidate();
        mOnSourceChanged = true;
        mFilmAudioRestorePending = true;
        mEventListener.onSourceChanged(getVideo());
        VideoStarts.onPrepare();
        FormatAttempts.onPrepare();
        mHasPlayedSource = false;
        mHasRenderedFirstFrame = false;
        mOnPlayDelivered = false;
        mHasPendingSeek = false;
        if (video != null && video.isFilm()) {
            UtubotFilmStart.phase(UtubotFilmStart.PHASE_PREPARE, mediaSource.getClass().getSimpleName()
                    + (textMerge ? " with a subtitle" : "") + (mFilmAttached.isEmpty() ? "" : " " + mFilmAttached.size() + " subtitles"));
        }
        mPlayer.prepare(mediaSource);
        // Its first seconds are looked at closely: the check may be 2 s away, past its first frame
        Utils.removeCallbacks(mHealthCheck);
        Utils.postDelayed(mHealthCheck, PlaybackHealth.START_TICK_MS);
    }

    /**
     * The HQ captions of the backend, when they were fetched in time (see setVideo; the ones that come later are added by
     * {@link #onUtubotCaptionsReady}). Not in the merged live sources: their tracks are filtered by codec and bitrate, which a text
     * track has none of.
     */
    private MediaSource attachUtubotCaptions(MediaSource mediaSource) {
        Video video = getVideo();
        mUtubotBaseSource = null;
        mUtubotCaptionsAttached = false;
        mUtubotCaptionsSelectPending = false;

        if (!UtubotSettings.isBuiltIn() || !mUtubotCaptionsEnabled || video == null || video.isFilm() || mediaSource instanceof MergingMediaSource) {
            return mediaSource;
        }

        mUtubotBaseSource = mediaSource;
        MediaSource merged = UtubotCaptions.attach(mContext, mediaSource, video.videoId);
        mUtubotCaptionsAttached = merged != mediaSource;
        mUtubotCaptionsSelectPending = mUtubotCaptionsAttached
                && UtubotCaptions.shouldSelect(isUtubotAutoCaptionsEnabled(), mUtubotCaptionsSelectRequested);
        return merged;
    }

    /**
     * The HQ captions came after the source was opened (a job that was running, or an answer that was late). The source is opened
     * again with them where the video is, and the track is selected when it is wanted: captions the user asked for always, the others
     * with the setting "Select HQ captions automatically".
     */
    private void onUtubotCaptionsReady(String videoId, Captions captions, boolean requested) {
        Video video = getVideo();

        if (mPlayer == null || mUtubotBaseSource == null || mUtubotCaptionsAttached || video == null || !videoId.equals(video.videoId)
                || mPlayer.getPlaybackState() == Player.STATE_IDLE || mPlayer.getPlaybackState() == Player.STATE_ENDED) {
            return;
        }

        MediaSource merged = UtubotCaptions.attach(mContext, mUtubotBaseSource, videoId);

        if (merged == mUtubotBaseSource) {
            return;
        }

        Log.d(TAG, "HQ captions of %s are ready: opening the source again with them at %s ms", videoId, mPlayer.getCurrentPosition());

        mUtubotCaptionsAttached = true;
        mUtubotCaptionsSelectPending = UtubotCaptions.shouldSelect(isUtubotAutoCaptionsEnabled(),
                requested || mUtubotCaptionsSelectRequested);

        if (requested) {
            MessageHelpers.showMessage(mContext, R.string.utubot_captions_ready);
        }

        mTrackSelectorManager.invalidate();
        mPlayer.prepare(merged, false, false);
    }

    /**
     * Off for the muted previews of the cards: no captions, no waiting for a job
     */
    public void setUtubotCaptionsEnabled(boolean enabled) {
        mUtubotCaptionsEnabled = enabled;
    }

    private boolean isUtubotAutoCaptionsEnabled() {
        return UtubotSettings.instance(mContext).isAutoCaptionsEnabled();
    }

    /**
     * Selects the HQ captions track of the video once the tracks are there, when it's set to
     */
    private void selectUtubotCaptions() {
        Video video = getVideo();

        if (!mUtubotCaptionsSelectPending || video == null) {
            return;
        }

        // What was read before these tracks were there (e.g. by the subtitle button) is not what the player has now
        mTrackSelectorManager.invalidateSubtitles();
        Set<MediaTrack> subtitleTracks = mTrackSelectorManager.getSubtitleTracks();

        if (subtitleTracks == null) {
            return;
        }

        for (MediaTrack track : subtitleTracks) {
            if (track.format != null && UtubotCaptions.isCaptionTrackOf(track.format.id, video.videoId)) {
                mUtubotCaptionsSelectPending = false;
                mUtubotCaptionsSelectRequested = false;
                mTrackSelectorManager.selectTrack(track);
                mEventListener.onTrackSelected(ExoFormatItem.from(track));
                return;
            }
        }
    }

    public long getPositionMs() {
        if (mPlayer == null) {
            return -1;
        }

        if (mHasPendingSeek) {
            return mPendingSeekMs;
        }

        long framePositionMs = mFrameStepper.getPositionMs();

        return framePositionMs != -1 ? framePositionMs : mPlayer.getCurrentPosition();
    }

    /**
     * NOTE: Pos gathered from content block data may slightly exceed video duration
     * (e.g. 302200 when duration is 302000).
     */
    public void setPositionMs(long positionMs) {
        // Url list videos at load stage has undefined (-1) length. So, we need to remove length check.
        if (mPlayer != null && positionMs >= 0 && positionMs <= getDurationMs()) {
            PlayerCommands.onSeek(PlayerCommands.SOURCE_APP, positionMs);
            VideoStarts.onSeek(positionMs);

            if (!mHasRenderedFirstFrame) {
                mHasPendingSeek = true;
                mPendingSeekMs = positionMs;
                return;
            }

            mHasPendingSeek = false;
            mPlayer.seekTo(positionMs);
        }
    }

    private void applyPendingSeek() {
        if (!mHasPendingSeek || mPlayer == null) {
            return;
        }

        long positionMs = mPendingSeekMs;
        mHasPendingSeek = false;
        mPlayer.seekTo(positionMs);
    }

    public long getBufferedPositionMs() {
        return mPlayer != null ? mPlayer.getBufferedPosition() : -1;
    }

    public long getDurationMs() {
        if (mPlayer == null) {
            return -1;
        }

        long duration = mPlayer.getDuration();
        return duration != C.TIME_UNSET ? duration : -1;
    }

    public void setPlayWhenReady(boolean play) {
        if (mPlayer != null) {
            if (mPlayer.getPlayWhenReady() != play) {
                PlayerCommands.onPlayWhenReady(play, PlayerCommands.SOURCE_APP, mPlayer.getCurrentPosition());
            }

            mPlayer.setPlayWhenReady(play);
        }
    }

    public boolean getPlayWhenReady() {
        if (mPlayer == null) {
            return false;
        }

        return mPlayer.getPlayWhenReady();
    }

    public boolean isPlaying() {
        return ExoUtils.isPlaying(mPlayer);
    }
    
    public boolean isLoading() {
        return ExoUtils.isLoading(mPlayer);
    }

    public boolean isBuffering() {
        return ExoUtils.isBuffering(mPlayer);
    }
    
    public boolean containsMedia() {
        if (mPlayer == null) {
            return false;
        }

        return mPlayer.getPlaybackState() != Player.STATE_IDLE;
    }
    
    public void release() {
        UtubotPlayerLog.event("player.release");
        UtubotFilmStart.summary();
        UtubotAudioState.log(mContext, UtubotAudioState.MOMENT_PLAYER_RELEASE);

        if (UtubotSettings.isBuiltIn()) {
            UtubotManager.instance(mContext).stopFollowingCaptions(mUtubotCaptionsListener);
        }

        mUtubotBaseSource = null;
        mFilmBaseSource = null;
        FilmBufferPlan.setFilmBitsPerS(0);
        mFilmAttached.clear(); // the source is gone: what it carried is gone with it (the pick itself stays for the next open)
        mFilmTimingOffsetMs = 0; // the renderer is gone with the player: the next one starts at the identity
        mFilmTimingScale = 1;
        mFilmTimingSentOffsetMs = 0;
        mFilmTimingSentScale = 1;
        mTrackSelectorManager.release();
        mMediaSourceFactory.release();
        releasePlayer();
        mPlayerView = null;
        // Don't destroy it (needed inside the bridge)!
        //mEventListener = null;
    }
    
    public void setPlayer(SimpleExoPlayer player) {
        mPlayer = player;
        player.addListener(this);
        // Set by the view after this (see onSurfaceSizeChanged)
        mHasSurface = false;
        mHasRenderedFirstFrame = false;
        mOnPlayDelivered = false;
        mHasPendingSeek = false;
        player.addAnalyticsListener(mDiagnosticsListener);
        Utils.postDelayed(mHealthCheck, mHealth.getTickMs());
        mRangeMuter.setPlayer(player);
    }

    /**
     * Enables {@link #nextFrame()}. Pass the video renderer of the player set with {@link #setPlayer(SimpleExoPlayer)}.
     */
    public void setVideoRenderer(DebugInfoMediaCodecVideoRenderer renderer) {
        mFrameStepper.setPlayer(mPlayer, renderer);
        mVideoRenderer = renderer;
    }

    /**
     * Enables {@link #setFilmSubtitleTiming(long, double)}. Pass the text renderer of the player set with {@link #setPlayer(SimpleExoPlayer)}
     * (see CustomOverridesRenderersFactory#getTextRenderer); null drops the timing of the subtitles from the internet.
     */
    public void setTextRenderer(@Nullable PlayerMessage.Target renderer) {
        mTextRenderer = renderer;
    }

    /**
     * Where the video starts (e.g. a resume's position) and what with, and the frames decoded first to get there
     */
    private VideoStarts.FirstFrame getFirstFrame() {
        DebugInfoMediaCodecVideoRenderer renderer = mVideoRenderer;

        return VideoStarts.FirstFrame.of(mPlayer != null ? mPlayer.getCurrentPosition() : -1, mPlayer != null ? mPlayer.getVideoFormat() : null,
                renderer != null ? renderer.getSkippedToPosition() : 0, renderer != null ? renderer.getSkipStartMs() : -1);
    }

    /**
     * For the diagnostics (see #checkHealth). Pass the one of the player set with {@link #setPlayer(SimpleExoPlayer)}.
     */
    public void setAudioClockInfo(@Nullable AudioClockInfo audioClockInfo) {
        mAudioClockInfo = audioClockInfo;
    }

    /**
     * Pauses (if playing) and shows the next frame. Live streams aren't stepped.
     */
    public void nextFrame() {
        if (getVideo() != null && getVideo().isLive) {
            return;
        }

        mFrameStepper.stepForward();
    }

    //@Override
    //public void setEventListener(PlayerEventListener eventListener) {
    //    mEventListener = eventListener;
    //}
    
    public void setPlayerView(PlayerView playerView) {
        mPlayerView = playerView;
    }
    
    public void setTrackSelector(DefaultTrackSelector trackSelector) {
        mTrackSelectorManager.setTrackSelector(trackSelector);

        if (mContext != null && trackSelector != null && PlayerTweaksData.instance(mContext).isTunneledPlaybackEnabled()) {
            // Enable tunneling if supported by the current media and device configuration.
            if (VERSION.SDK_INT >= 21) {
                trackSelector.setParameters(trackSelector.buildUponParameters().setTunnelingAudioSessionId(C.generateAudioSessionIdV21(mContext)));
            }
        }
    }
    
    public void setVideo(Video video) {
        // Another video: the subtitle it carries from its first source is its own pick when its file is on the TV already, the rest
        // of its choice is applied by UtubotFilmSubtitlesController once the tracks are there
        UtubotFilmSubtitles.Choice carried = rememberedFilmSubtitleChoice(video);
        setFilmSubtitlePick(carried == null ? null
                : FilmSubtitle.of(UtubotFilmSubtitles.file(mContext, video.film.videoId(), carried), carried.id, carried.lang));

        if (carried != null) { // the carried choice's sync and delay are the renderer's map from the first selection on
            mFilmTimingOffsetMs = carried.syncMs + carried.delayMs;
            mFilmTimingScale = carried.syncScale;
        }

        mFilmBaseSource = null;
        mFilmSelectPendingId = null;
        mFilmAttached.clear();

        Video previous = getVideo();
        mVideo = new WeakReference<>(video);

        // What is open still belongs to the previous video until the next source is opened: its captions must not be added to it
        if (previous != null && (video == null || !Helpers.equals(previous.videoId, video.videoId))) {
            mUtubotBaseSource = null;
            mUtubotCaptionsAttached = false;
            mUtubotCaptionsSelectPending = false;
            mUtubotCaptionsSelectRequested = false;
        }

        // The Processed tile's request for this video: taken once, kept for the playback it starts (also when its captions come later)
        if (video != null && UtubotCaptionsOpen.take(video.videoId)) {
            mUtubotCaptionsSelectRequested = true;
        }

        if (UtubotSettings.isBuiltIn() && mUtubotCaptionsEnabled) {
            if (video != null && !video.isFilm()) {
                UtubotManager.instance(mContext).followCaptions(video.videoId, mUtubotCaptionsListener);
            } else {
                UtubotManager.instance(mContext).stopFollowingCaptions(mUtubotCaptionsListener);
            }
        }
    }
    
    public Video getVideo() {
        return mVideo != null ? mVideo.get() : null;
    }
    
    public List<FormatItem> getVideoFormats() {
        return ExoFormatItem.from(mTrackSelectorManager.getVideoTracks());
    }
    
    public List<FormatItem> getAudioFormats() {
        return ExoFormatItem.from(mTrackSelectorManager.getAudioTracks());
    }
    
    public List<FormatItem> getSubtitleFormats() {
        return ExoFormatItem.from(mTrackSelectorManager.getSubtitleTracks());
    }
    
    public void selectFormat(FormatItem formatItem) {
        if (formatItem != null && formatItem.getTrack() != null) {
            FormatItem selectedFormatItem = getSelectedFormat(formatItem.getTrack().rendererIndex);
            if (!isSelected(formatItem, selectedFormatItem)) {
                if (UtubotPlayerLog.isEnabled()) {
                    UtubotPlayerLog.event("player.track.selected", "type " + formatItem.getType() + " " + formatItem.getTitle());
                }

                mTrackSelectorManager.selectTrack(formatItem.getTrack());
                mEventListener.onTrackSelected(formatItem);
            }
        }
    }

    /**
     * Subtitles are told apart by their language, so the HQ track of the backend and a track of YouTube in the same language are not
     * the same pick. Two tracks of the file in one language are two picks too (an English track and a forced or SDH one): their ids
     * tell them apart, and only the very track on the player is "already selected" (UTB-2266).
     */
    static boolean isSelected(FormatItem formatItem, @Nullable FormatItem selectedFormatItem) {
        if (!formatItem.equals(selectedFormatItem)) {
            return false;
        }

        if (formatItem.getType() != FormatItem.TYPE_SUBTITLE) {
            return true;
        }

        if (!UtubotCaptions.isSameSource(formatItem.getFormatId(), selectedFormatItem.getFormatId())) {
            return false;
        }

        String id = formatItem.getFormatId();
        String selectedId = selectedFormatItem.getFormatId();

        return id == null || selectedId == null || id.equals(selectedId);
    }

    public FormatItem getVideoFormat() {
        return getSelectedFormat(TrackSelectorManager.RENDERER_INDEX_VIDEO);
    }

    public FormatItem getAudioFormat() {
        return getSelectedFormat(TrackSelectorManager.RENDERER_INDEX_AUDIO);
    }

    public FormatItem getSubtitleFormat() {
        return getSelectedFormat(TrackSelectorManager.RENDERER_INDEX_SUBTITLE);
    }

    private FormatItem getSelectedFormat(int rendererIndex) {
        return ExoFormatItem.from(mTrackSelectorManager.getSelectedTrack(rendererIndex));
    }

    @Override
    public void onTracksChanged(TrackGroupArray trackGroups, TrackSelectionArray trackSelections) {
        Log.d(TAG, "onTracksChanged: start: groups length: " + trackGroups.length);

        if (trackGroups.length == 0) {
            Log.i(TAG, "onTracksChanged: Hmm. Strange. Received empty groups, no selections. Why is this happens only on next/prev videos?");
            return;
        }

        notifyOnVideoLoad();
        selectUtubotCaptions();
        selectFilmSubtitle();
        syncFilmSubtitleTiming(); // the selection changed (or the source was prepared again): the renderer's map follows it
        handleFilmAudio(trackGroups, trackSelections);
        SubtitleTrackLog.logTracks(trackGroups, trackSelections);

        for (TrackSelection selection : trackSelections.getAll()) {
            if (selection != null && selection.length() > 0) { // a selection of no track has no format to read
                if (UtubotPlayerLog.isEnabled()) {
                    Format selected = selection.getFormat(0);
                    UtubotPlayerLog.event("player.track", selected.sampleMimeType + " " + selected.codecs + " " + selected.language);
                }

                // EXO: 2.12.1
                //Format format = selection.getSelectedFormat();

                // EXO: 2.13.1
                Format format = selection.getFormat(0);

                mEventListener.onTrackChanged(ExoFormatItem.from(format));

                mTrackFormatter.setFormat(format);
            }
        }
        
        setQualityInfo(mTrackFormatter.getQualityLabel());

        // Manage audio focus. E.g. use Spotify when audio is disabled. (NOT NEEDED!!!)
        //MediaTrack audioTrack = mTrackSelectorManager.getAudioTrack();
        //ExoPlayerInitializer.enableAudioFocus(mPlayer, audioTrack != null && !audioTrack.isEmpty());
    }

    /**
     * A film's audio tracks go to the player log (every track, with its title, language, channels, flags and whether it plays), and the
     * track the viewer picked for this title the last time is put back.
     */
    private void handleFilmAudio(TrackGroupArray trackGroups, TrackSelectionArray trackSelections) {
        Video video = getVideo();

        if (video == null || !video.isFilm()) {
            return;
        }

        AudioTrackRoles.logTracks(trackGroups, trackSelections);

        if (mFilmAudioRestorePending) {
            mFilmAudioRestorePending = false;
            restoreFilmAudioChoice(video);
        }
    }

    private void restoreFilmAudioChoice(Video video) {
        UtubotFilmAudioChoice choice = new UtubotFilmAudioChoice.Store(mContext).get(video.film.progressId);
        Set<MediaTrack> tracks = mTrackSelectorManager.getAudioTracks();

        if (choice == null || tracks == null) {
            return;
        }

        List<MediaTrack> candidates = new ArrayList<>();
        List<Format> formats = new ArrayList<>();

        for (MediaTrack track : tracks) {
            if (track.format != null) {
                candidates.add(track);
                formats.add(track.format);
            }
        }

        int index = choice.indexIn(formats);

        if (index >= 0) {
            selectFormat(ExoFormatItem.from(candidates.get(index)));
        }
    }

    private void notifyOnVideoLoad() {
        if (mOnSourceChanged) {
            mOnSourceChanged = false;

            mEventListener.onVideoLoaded(getVideo());

            if (mOnVideoLoaded != null) {
                mOnVideoLoaded.run();
            }

            // Produce thread sync problems
            // Attempt to read from field 'java.util.TreeMap$Node java.util.TreeMap$Node.left' on a null object reference
            //mTrackSelectorManager.fixTracksSelection();
        }
    }

    @Override
    public void onPlayerError(ExoPlaybackException error) {
        Log.e(TAG, "onPlayerError: " + error);

        // NOTE: Player is released at this point. So, there is no sense to restore the playback here.

        Throwable nested = error.getCause() != null ? error.getCause() : error;
        UtubotPlayerLog.error("player.error", nested);

        mEventListener.onEngineError(error.type, error.rendererIndex, nested);
    }

    /** What the player and the film's disk cache say when a gap ends: how much of the stream was buffered, and how much of the file is cached */
    private String gapDetail() {
        StringBuilder text = new StringBuilder("buffered ").append(mPlayer != null ? mPlayer.getBufferedPercentage() : -1).append('%');
        FilmCacheSession session = mContext == null ? null : FilmCache.instance(mContext).session();

        if (session != null) {
            text.append(", cached ").append(session.status().cachedPercent).append('%');
        }

        return text.toString();
    }

    @Override
    public void onPlayerStateChanged(boolean playWhenReady, int playbackState) {
        if (BuildConfig.DEBUG) {
            Log.d(TAG, "onPlayerStateChanged: " + TrackSelectorUtil.stateToString(playbackState));
        }

        PlayerCommands.onState(playbackState, getPositionMs());

        if (UtubotPlayerLog.isEnabled()) {
            UtubotPlayerLog.event("player.state", TrackSelectorUtil.stateToString(playbackState) + (playWhenReady ? " play" : " pause") + " at "
                    + getPositionMs());

            if (playbackState == Player.STATE_IDLE || playbackState == Player.STATE_ENDED || !playWhenReady) {
                UtubotPlayerLog.flushAsync(); // pause, stop, end: written off the player's threads
            }
        }

        boolean isPlayPressed = Player.STATE_READY == playbackState && playWhenReady;
        boolean isPausePressed = Player.STATE_READY == playbackState && !playWhenReady;
        boolean isPlaybackEnded = Player.STATE_ENDED == playbackState && playWhenReady;
        boolean isBuffering = Player.STATE_BUFFERING == playbackState && playWhenReady;
        Video video = getVideo();
        boolean isFilm = video != null && video.isFilm();

        if (isFilm) {
            if (isBuffering) {
                UtubotFilmStart.gapStarted();
            } else if (UtubotFilmStart.isGapOpen()) {
                UtubotFilmStart.gapEnded(gapDetail());
            }
        }

        // Fix chapters (seek and play) after playback ends
        if (isPlaybackEnded && mIsEnded) {
            return;
        }

        if (playWhenReady) {
            mFrameStepper.onPlay();
        }

        if (isPlayPressed) {
            VideoStarts.onPlaying(mHasSurface);
            onHealthPlaying();
            mOnPlayDelivered = true;
            mEventListener.onPlay();

            if (isFilm) {
                UtubotFilmStart.phase(UtubotFilmStart.PHASE_PLAYING, "at " + getPositionMs() + " ms");
            }

            if (mHasRenderedFirstFrame) {
                applyPendingSeek();
            }
        } else if (isPausePressed) {
            mHealth.onInterrupted(PlaybackHealth.RESUMED_BY_PAUSE);
            mEventListener.onPause();
        } else if (isPlaybackEnded) {
            mEventListener.onPlayEnd();
            mIsEnded = true;
        } else if (isBuffering) {
            mHealth.onInterrupted(PlaybackHealth.RESUMED_BY_BUFFERING);
            mEventListener.onBuffering();
        }

        if (getPositionMs() < getDurationMs()) {
            mIsEnded = false;
        }
    }

    @Override
    public void onPositionDiscontinuity(int reason) {
        Log.e(TAG, "onPositionDiscontinuity");

        if (reason == Player.DISCONTINUITY_REASON_SEEK) {
            UtubotPlayerLog.event("player.seek", String.valueOf(getPositionMs()));
            mFrameStepper.onSeek();
            // Any seek (SponsorBlock, chapters, remote, not only the UI's): its buffering comes before onSeekProcessed and isn't a stall
            FormatAttempts.onSeek();
            mHealth.onInterrupted(PlaybackHealth.RESUMED_BY_SEEK);
        }

        mRangeMuter.onSeek();

        // Fix video loop on 480p with legacy codes enabled
        if (reason == Player.DISCONTINUITY_REASON_PERIOD_TRANSITION) {
            mPlayer.stop();
            mEventListener.onPlayEnd();
        }
    }

    @Override
    public void onSeekProcessed() {
        mEventListener.onSeekEnd();
    }

    public float getSpeed() {
        if (mPlayer != null) {
            return mPlayer.getPlaybackParameters().speed;
        } else {
            return -1;
        }
    }

    public void setSpeed(float speed) {
        if (mPlayer != null && speed > 0) {
            if (PlayerTweaksData.instance(mContext).isAudioTimeStretchingEnabled()) {
                mPlayer.setPlaybackParameters(new PlaybackParameters(speed, mPlayer.getPlaybackParameters().pitch));
            } else {
                mPlayer.setPlaybackParameters(new PlaybackParameters(speed, speed));
            }

            mTrackFormatter.setSpeed(speed);
            setQualityInfo(mTrackFormatter.getQualityLabel());
            mEventListener.onSpeedChanged(speed);
        }
    }

    public float getPitch() {
        if (mPlayer != null) {
            return mPlayer.getPlaybackParameters().pitch;
        } else {
            return -1;
        }
    }

    public void setPitch(float pitch) {
        if (mPlayer != null && pitch > 0) {
            mPlayer.setPlaybackParameters(new PlaybackParameters(mPlayer.getPlaybackParameters().speed, pitch));
        }
    }

    public void setVolume(float volume) {
        if (mPlayer != null && volume >= 0) {
            mVolume = Math.min(volume, 1f);
            mPlayer.setVolume(mIsMuted ? 0 : mVolume);

            //applyVolumeBoost(volume);
        }
    }
    
    public float getVolume() {
        if (mPlayer != null) {
            return mIsMuted ? mVolume : mPlayer.getVolume();
        } else {
            return 1;
        }
    }

    /**
     * Mutes the sound during the ranges of the video that's open (see CensoredWords). Opening another video drops them.
     */
    public void setMuteRanges(@Nullable List<Range> ranges) {
        mRangeMuter.setRanges(ranges);
    }

    private void onMuteChanged(boolean muted) {
        if (mPlayer == null) {
            mIsMuted = false;
            return;
        }

        if (muted && !mIsMuted) {
            mVolume = mPlayer.getVolume();
        }

        mIsMuted = muted;
        mPlayer.setVolume(muted ? 0 : mVolume);
    }

    /**
     * Fixes video artifacts when switching to the next video.<br/>
     * Also could help with memory leaks(??)<br/>
     * Without this also you'll have problems with track quality switching(??).
     */
    public void resetPlayerState() {
        if (containsMedia()) {
            mPlayer.stop(true);
        }
    }
    
    public void setOnVideoLoaded(Runnable onVideoLoaded) {
        mOnVideoLoaded = onVideoLoaded;
    }

    private void onFramePositionChanged(long positionMs) {
        if (mPlayerView != null) {
            mPlayerView.setFramePositionMs(positionMs);
        }
    }

    private void setQualityInfo(String qualityInfoStr) {
        if (mPlayerView != null && qualityInfoStr != null) {
            mPlayerView.setQualityInfo(qualityInfoStr);
        }
    }

    private void applyVolumeBoost(float volume) {
        if (mPlayer == null) {
            return;
        }

        if (mVolumeBooster != null) {
            mPlayer.removeAudioListener(mVolumeBooster);
            mVolumeBooster = null;
        }

        // 5.1 audio cannot be boosted (format isn't supported error)
        // also, other 2.0 tracks in 5.1 group is already too loud. so cancel them too.
        if (volume > 1f && !contains51Audio() && Build.VERSION.SDK_INT >= 19) {
            mVolumeBooster = new VolumeBooster(true, volume, null);
            mPlayer.addAudioListener(mVolumeBooster);
        }
    }
    
    private boolean contains51Audio() {
        if (mTrackSelectorManager == null || mTrackSelectorManager.getAudioTracks() == null) {
            return false;
        }

        for (MediaTrack track : mTrackSelectorManager.getAudioTracks()) {
            if (TrackSelectorUtil.is51Audio(track.format)) {
                return true;
            }
        }

        return false;
    }

    private void releasePlayer() {
        Utils.removeCallbacks(mHealthCheck);
        // Left before its start played: what it played of it
        onStartFrames(mHealth.endStart());
        LastState.onPlayer(mContext, false, false);
        mFrameStepper.setPlayer(null, null);
        mVideoRenderer = null;
        mTextRenderer = null;
        mRangeMuter.setPlayer(null);
        mHasPendingSeek = false;

        if (mPlayer == null) {
            return;
        }

        try {
            mPlayer.removeListener(this);
            mPlayer.removeAnalyticsListener(mDiagnosticsListener);
            mPlayer.stop(true); // Cause input lags due to high cpu load?
            mPlayer.clearVideoSurface();
            mPlayer.release();
        } catch (ArrayIndexOutOfBoundsException e) { // thrown on stop()
            e.printStackTrace();
        } catch (RuntimeException e) { // a player that is already released or broken must not take the screen down with it
            UtubotPlayerLog.error("player.release.failed", e);
        } finally {
            mPlayer = null;
        }
    }
}
