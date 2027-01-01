package com.liskovsoft.smartyoutubetv2.common.utubot;

import androidx.annotation.Nullable;

import org.json.JSONException;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * The objects of the u-tubot wire contract (ai/CONTRACT.md)
 */
public final class UtubotModels {
    public static final String STATUS_READY = "ready";
    public static final String STATUS_PENDING = "pending";
    public static final String STATUS_FAILED = "failed";
    /** The video has no transcript yet; the user may have one made in the background */
    public static final String STATUS_NEEDS_TRANSCRIPT = "needs_transcript";
    public static final String TRANSCRIPT_OK = "ok";
    public static final String TRANSCRIPT_READY = "ready";
    public static final String TRANSCRIPT_NONE = "none";
    public static final String TRANSCRIPT_DELAYED = "delayed";
    public static final String TRANSCRIPT_TRANSCRIBING = "transcribing";
    public static final String TRANSCRIPT_FAILED = "failed";
    /** A field the backend did not send */
    public static final int UNKNOWN = -1;
    public static final String ACTION_NONE = "none";
    public static final String ACTION_MARK = "mark";
    public static final String ACTION_HIDE = "hide";

    private UtubotModels() {
    }

    /**
     * What the app knows about a video from its card
     */
    /**
     * The stream a film cut is built for. The backend derives the id from {@code sourceKey} and {@code releaseKey}; the poster is the
     * public image address of the title, the language the viewer's subtitle language.
     */
    public static final class FilmMeta {
        public String sourceKey;
        public String releaseKey;
        public long releaseDurationMs;
        public String fileName;
        public long streamSize;
        public float streamFps;
        public String subtitleLanguage;
        public String poster;
        /** The stream address, for a Watch it job only: sent so the server can download the release, never stored or logged */
        @Nullable public transient String streamUrl;

        /** The facts of the release as the backend takes them (ai/CONTRACT.md, "Cuts of films and episodes"); the poster and the stream address are not facts */
        public static FilmMeta of(UtubotFilmPlay film) {
            FilmMeta facts = new FilmMeta();
            facts.sourceKey = film.sourceKey();
            facts.releaseKey = film.releaseKey();
            facts.releaseDurationMs = film.releaseDurationMs();
            facts.fileName = film.streamName;
            facts.streamSize = film.sizeBytes;
            facts.streamFps = film.streamFps();
            facts.subtitleLanguage = film.subtitleLanguage();
            facts.poster = film.poster;
            facts.streamUrl = film.streamUrl;
            return facts;
        }

        /**
         * The facts in the wire names, the one place they are spelled: a cut's query and a screen state's film object both take this map.
         * An unknown fact is left out, never sent empty; the values are a String, a Long or a Float.
         */
        public Map<String, Object> facts() {
            Map<String, Object> facts = new LinkedHashMap<>();
            facts.put("source_kind", UtubotFilmPlay.SOURCE_KIND);
            putKnown(facts, "source_key", sourceKey);
            putKnown(facts, "release_key", releaseKey);

            if (releaseDurationMs > 0) {
                facts.put("release_duration_ms", releaseDurationMs);
            }

            putKnown(facts, "file_name", fileName);

            if (streamSize > 0) {
                facts.put("stream_size", streamSize);
            }

            if (streamFps > 0) {
                facts.put("stream_fps", streamFps);
            }

            putKnown(facts, "sub_lang", subtitleLanguage);
            return facts;
        }

        private static void putKnown(Map<String, Object> facts, String key, @Nullable String value) {
            if (value != null && !value.isEmpty()) {
                facts.put(key, value);
            }
        }
    }

    public static final class VideoMeta {
        public String videoId;
        public String title;
        public String channel;
        public String channelId;
        public long durationSec;
        public String published;
        public String views;
        public boolean isShort;
        public boolean isLive;
        public String description;
        /** Only sent when true: an unknown subscription must not read as "not subscribed". */
        public boolean isSubscribed;
        /** A film or an episode: the facts of its release, which the backend needs to cut it from its subtitles. Null for a YouTube video. */
        public FilmMeta film;

        public JSONObject toJson() throws JSONException {
            JSONObject json = new JSONObject();
            json.put("video_id", videoId);
            putIfPresent(json, "title", title);
            putIfPresent(json, "channel", channel);
            putIfPresent(json, "channel_id", channelId);
            if (durationSec > 0) {
                json.put("duration_s", durationSec);
            }
            putIfPresent(json, "published", published);
            putIfPresent(json, "views", views);
            json.put("is_short", isShort);
            json.put("is_live", isLive);
            putIfPresent(json, "description", description);
            if (isSubscribed) {
                json.put("is_subscribed", true);
            }
            return json;
        }

        private static void putIfPresent(JSONObject json, String key, String value) throws JSONException {
            if (value != null && !value.isEmpty()) {
                json.put(key, value);
            }
        }
    }

    public static final class Flag {
        public String kind;
        public String label;
        public double severity;
        public String reason;
    }

    public static final class Verdict {
        public String videoId;
        public String status = STATUS_PENDING;
        public String action = ACTION_NONE;
        @Nullable public String markLabel;
        public List<Flag> flags = Collections.emptyList();
        @Nullable public String titleQuestion;
        @Nullable public String answerShort;
        public boolean insightReady;
        public boolean captionsReady;

        public boolean isReady() {
            return STATUS_READY.equals(status);
        }
    }

    public static final class Inflation {
        public long durationSec;
        public long essentialSec;
        public double ratio;
    }

    /**
     * What an answer of the backend (a summary, an insight) says about the transcript it is made from. The text is there only
     * when it is {@link #STATUS_READY}; otherwise these fields say why (see "Transcript status" of ai/CONTRACT.md). An older backend sends none.
     */
    public abstract static class Answer {
        public String status = STATUS_PENDING;
        @Nullable public String error;
        @Nullable public String source;
        /** Where the transcript stands: none, delayed, transcribing, ok or failed */
        @Nullable public String transcriptStatus;
        /** The user may have the audio transcribed (with a video without captions, or after a failed transcription) */
        public boolean canTranscribe;
        /** What the backend tells the user, e.g. why there is no summary */
        @Nullable public String message;
        /** Why a video can't be summarized (private, members_only, age_restricted, unavailable, forbidden, too_long, live): asking again changes nothing */
        @Nullable public String reason;
        public int estimateSec = UNKNOWN;
        public int retryAfterSec = UNKNOWN;
        /** Transcription progress, 0 to 100 */
        public int progressPercent = UNKNOWN;

        public boolean isReady() {
            return STATUS_READY.equals(status);
        }

        public boolean isPending() {
            return STATUS_PENDING.equals(status);
        }

        public boolean isFailed() {
            return STATUS_FAILED.equals(status);
        }

        /** No captions to summarize: the user decides on a background transcription */
        public boolean needsTranscript() {
            return STATUS_NEEDS_TRANSCRIPT.equals(status) || TRANSCRIPT_NONE.equals(transcriptStatus);
        }

        /** YouTube is slowing the backend down: ask again after {@link #retryAfterSec} */
        public boolean isDelayed() {
            return TRANSCRIPT_DELAYED.equals(transcriptStatus);
        }

        public boolean isTranscribing() {
            return TRANSCRIPT_TRANSCRIBING.equals(transcriptStatus);
        }

        /**
         * An answer of the moment: not a result. It is shown and asked for again; it is never kept (see UtubotManager).
         */
        public boolean isTransient() {
            return needsTranscript() || isDelayed() || isTranscribing();
        }
    }

    public static final class Insight extends Answer {
        public String videoId;
        @Nullable public String titleQuestion;
        @Nullable public String answer;
        public double answerConfidence;
        @Nullable public String summary;
        public List<String> keyPoints = Collections.emptyList();
        @Nullable public Inflation inflation;
    }

    public static final class Summary extends Answer {
        public String videoId;
        public String prompt;
        @Nullable public String text;
    }

    /**
     * The state of a video's transcript (`GET /v1/videos/{id}/transcript`, the answer of `POST .../transcribe`)
     */
    public static final class Transcript {
        public String videoId;
        public String status = "unknown";
        public int progressPercent = UNKNOWN;
        public int estimateSec = UNKNOWN;
        @Nullable public String error;

        public boolean isDone() {
            return TRANSCRIPT_OK.equals(status) || TRANSCRIPT_READY.equals(status);
        }

        public boolean isTranscribing() {
            return TRANSCRIPT_TRANSCRIBING.equals(status) || "queued".equals(status) || "running".equals(status);
        }

        public boolean isFailed() {
            return TRANSCRIPT_FAILED.equals(status);
        }
    }

    public static final class Prompt {
        public String id;
        public String key;
        public String label;
        public boolean isDefault;
    }

    public static final class PromptSet {
        public String id;
        public String name;
        public String version;
        @Nullable public String sourceUrl;
        public List<Prompt> prompts = new ArrayList<>();
    }

    public static final class PromptList {
        @Nullable public String defaultKey;
        /**
         * The prompt of the passive side panel (the answer to prompt=panel). Null on a backend that has none.
         */
        @Nullable public String panelDefaultKey;
        public List<PromptSet> sets = new ArrayList<>();

        /**
         * Every prompt of every set, in the order of the sets
         */
        public List<Prompt> allPrompts() {
            List<Prompt> result = new ArrayList<>();

            for (PromptSet set : sets) {
                result.addAll(set.prompts);
            }

            return result;
        }

        /**
         * The first prompt of the list: what the passive panel falls back to on a backend that doesn't know prompt=panel
         */
        @Nullable
        public Prompt first() {
            List<Prompt> all = allPrompts();

            return all.isEmpty() ? null : all.get(0);
        }

        @Nullable
        public Prompt find(String key) {
            for (Prompt prompt : allPrompts()) {
                if (prompt.key.equals(key)) {
                    return prompt;
                }
            }

            return null;
        }
    }

    /**
     * A caption track the player holds, as {@code POST /v1/videos/{id}/captions/client} takes it
     */
    public static final class ClientCaptionTrack {
        public static final String KIND_AUTO = "auto";
        public static final String KIND_MANUAL = "manual";
        public static final String FORMAT_JSON3 = "json3";
        public static final String FORMAT_VTT = "vtt";

        public final String lang;
        public final String kind;
        public final String name;
        public final String format;
        public final String body;
        public final boolean original;

        public ClientCaptionTrack(String lang, String kind, String name, String format, String body, boolean original) {
            this.lang = lang;
            this.kind = kind;
            this.name = name;
            this.format = format;
            this.body = body;
            this.original = original;
        }
    }

    public static final class CaptionTrack {
        public String lang;
        public String label;
        public String url;
        public int speakers;
    }

    public static final class Captions {
        public static final String STATUS_NONE = "none";
        public static final String STATUS_QUEUED = "queued";
        public static final String STATUS_RUNNING = "running";

        public String status = STATUS_NONE;
        public double progress;
        public List<CaptionTrack> tracks = Collections.emptyList();

        public boolean isReady() {
            return STATUS_READY.equals(status) && !tracks.isEmpty();
        }
    }

    public static final class Me {
        public String user;
        public boolean assess;
        public boolean insight;
        public boolean captions;
        public boolean cuts;
    }

    //region Director's cuts

    /** The state of a preset for a video (the picker) and of a request (the queue and the follower) */
    public static final class CutState {
        public static final String NONE = "none";
        public static final String WAITING = "waiting";
        public static final String BUILDING = "building";
        public static final String NEEDS_TRANSCRIPT = "needs_transcript";
        public static final String READY = "ready";
        public static final String FAILED = "failed";

        private CutState() {
        }
    }

    /** One described cut of the owner ("Your cuts", `GET /v1/own-cuts`): the description, its name and where it stands */
    public static final class OwnCut {
        /** The identity of the description; the server builds, renames and reuses by it */
        public String key;
        public String name;
        public String prompt;
        public String state = CutState.NONE;
        @Nullable public String requestId;
        @Nullable public String videoId;
        @Nullable public String title;
        @Nullable public String error;
        /** Cut builds ahead of this one for the model; UNKNOWN when it is not queued */
        public int ahead = UNKNOWN;
        public double keptS = UNKNOWN;
        public int parts;
        /** How many titles this description was tried on */
        public int titles;
        @Nullable public Cut cut;

        public boolean isReady() {
            return CutState.READY.equals(state) && cut != null;
        }

        public boolean isBuilding() {
            return CutState.BUILDING.equals(state) || CutState.WAITING.equals(state) || CutState.NEEDS_TRANSCRIPT.equals(state);
        }

        /** Nothing is being built and nothing is ready here: it can be queued (a failure is retried) */
        public boolean canBuild() {
            return CutState.NONE.equals(state) || CutState.FAILED.equals(state);
        }
    }

    /** What "Build selected" got back: how many cuts were queued, how many were refused and the first reason */
    public static final class BuildResult {
        public int queued;
        public int refused;
        @Nullable public String firstError;
        public final List<String> requestIds = new ArrayList<>();
    }

    /** One channel's rule: the cut presets every new video of it gets in the background (set in the web settings, read by the TV) */
    public static final class AutoCutRule {
        public String channelId;
        @Nullable public String channelName;
        public List<String> presets = new ArrayList<>();

        public String name() {
            return channelName != null && !channelName.isEmpty() ? channelName : channelId;
        }
    }

    /** The automatic cuts of the account: the film Trailer switch, the channel rules and the presets a rule may name */
    public static final class AutoCutRules {
        public boolean trailer = true;
        public List<AutoCutRule> channels = new ArrayList<>();
        public List<CutPreset> presets = new ArrayList<>();

        /** The label of a preset id, the id itself when the server did not list it */
        public String labelOf(String presetId) {
            for (CutPreset preset : presets) {
                if (presetId.equals(preset.id) && preset.label != null) {
                    return preset.label;
                }
            }

            return presetId;
        }
    }

    /** The owner's described cuts for a video: {@link #cuts} were tried on it, {@link #elsewhere} are descriptions of other titles */
    public static final class OwnCuts {
        public List<OwnCut> cuts = Collections.emptyList();
        public List<OwnCut> elsewhere = Collections.emptyList();

        /** What "Build selected" can queue on this video: the ones not tried here yet and the failed ones */
        public List<OwnCut> buildable() {
            List<OwnCut> out = new ArrayList<>();

            for (OwnCut cut : cuts) {
                if (cut.canBuild()) {
                    out.add(cut);
                }
            }

            out.addAll(elsewhere);
            return out;
        }

        public boolean isEmpty() {
            return cuts.isEmpty() && elsewhere.isEmpty();
        }
    }

    /** A cut mode: Quick (transcript only) or Watched (picture analysis too) */
    public static final class CutMode {
        public static final String QUICK = "quick";
        public static final String WATCHED = "watched";
        public String id;
        public String label;
        public boolean defaultMode;
        public boolean available = true;
        @Nullable public String reason;
        public long etaSec = UNKNOWN;
    }

    /** One model a cut may build with (`GET /v1/videos/{id}/cuts` `models`): the local one first, then the choosable cloud ones */
    public static final class CutModel {
        public String id;
        public String label;
        /** Runs on the owner's own engine (no credits): the client marks the cloud ones */
        public boolean local;
        /** The model a request without one runs on */
        public boolean isDefault;
    }

    /** What a Watched cut looked at: its grid count, vision model, and the partial/coarse flags */
    public static final class CutWatched {
        public int grids = UNKNOWN;
        public String model;
        public boolean partial;
        public boolean coarse;
    }

    /** A kept part of a cut, for display */
    public static final class CutPart {
        public String label;
        public long startMs;
        public long endMs;
    }

    /**
     * A cut the backend built: the parts to keep and, the other way round, the ranges the TV skips. Every time is a millisecond of
     * the video the cut was built for (see ai/CONTRACT.md).
     */
    public static final class Cut {
        public String videoId;
        /** The length the cut was built for; the TV does not apply it to a video of another length */
        public long durationMs = UNKNOWN;
        public String label;
        public String summary;
        public List<CutPart> parts = Collections.emptyList();
        /** The sorted, non-overlapping complement of {@link #parts}: [from, to] pairs */
        public List<long[]> skipRangesMs = Collections.emptyList();
        public long keptMs = UNKNOWN;
        public String transcriptHash;
        public String presetId;
        public String model;
        public String mode = CutMode.QUICK;
        @Nullable public CutWatched watched;
        public String builtAt;
    }

    /** A row of the cut picker (`GET /v1/videos/{id}/cuts`): a preset and where its cut for this video stands */
    public static final class CutPreset {
        public String id;
        public String label;
        /** The backend's pick for a long video: the tighter no-filler cut is offered first */
        public boolean suggested;
        public String state = CutState.NONE;
        @Nullable public String requestId;
        @Nullable public String error;
        /** Cut builds that must finish their model work before this one starts; UNKNOWN when it is not queued */
        public int ahead = (int) UNKNOWN;
        @Nullable public Cut cut;
        /** A film's preset with no cut for this release: another release of the title has one that can be carried over (subtitle alignment) */
        @Nullable public String adjustFromVideoId;
        @Nullable public String adjustFromRelease;

        public boolean isReady() {
            return CutState.READY.equals(state) && cut != null;
        }

        /** The cut of another release can be moved onto this one without the model */
        public boolean canAdjust() {
            return adjustFromVideoId != null && !isReady() && !CutState.BUILDING.equals(state) && !CutState.WAITING.equals(state)
                    && !CutState.NEEDS_TRANSCRIPT.equals(state);
        }

        /** Nothing is being built: picking the preset starts a fresh request (a failure is retried) */
        public boolean canRequest() {
            return CutState.NONE.equals(state) || CutState.FAILED.equals(state);
        }

        /** The same preset's state for a mode (the top-level fields describe the caller's default) */
        @Nullable public Map<String, CutPreset> byMode = Collections.emptyMap();

        public CutPreset forMode(String mode) {
            if (byMode != null) {
                CutPreset chosen = byMode.get(mode);
                if (chosen != null) {
                    return chosen;
                }
            }
            return this;
        }
    }

    public static final class CutList {
        public boolean configured;
        public String defaultMode = CutMode.QUICK;
        public List<CutMode> modes = Collections.emptyList();
        /** request, channel, user or server: which of those decided {@link #defaultMode} */
        public String modeRule;
        @Nullable public String channelId;
        @Nullable public String channelName;
        /** The channel's own mode, null when it follows the user default; it wins over the user's choice */
        @Nullable public String channelMode;
        /** The preset to put first, when the video is long enough to suggest one; null otherwise */
        @Nullable public String suggestedPreset;
        public List<CutPreset> presets = Collections.emptyList();
        /**
         * The models a cut may build with, the local one first (`local`, `default`), then the owner's choosable cloud ones.
         * Empty when the server has no local cut model.
         */
        public List<CutModel> models = Collections.emptyList();
        /**
         * What the video opens with: the viewer's choice for it, else the preset used last. Null when there is none, so
         * the ready cuts are offered instead of one being picked for the viewer.
         */
        @Nullable public CutSelection selection;

        public CutMode mode(String id) {
            for (CutMode mode : modes) {
                if (id != null && id.equals(mode.id)) {
                    return mode;
                }
            }
            return null;
        }
    }

    /** The backend's answer to "which cut does this video open with" (see ai/CONTRACT.md) */
    public static final class CutSelection {
        /** chosen, last or off */
        public String source;
        public boolean off;
        @Nullable public String presetId;
        @Nullable public String requestId;
        public String state = CutState.NONE;
        @Nullable public Cut cut;

        public boolean isReady() {
            return !off && CutState.READY.equals(state) && cut != null;
        }
    }

    /** A cut request (`GET /v1/cuts/{id}`): what the phone queue shows and the TV long-polls */
    public static final class CutRequest {
        public String id;
        public String videoId;
        public String state = CutState.WAITING;
        public String source;
        public String presetId;
        public String prompt;
        public String error;
        public String title;
        public String channel;
        @Nullable public String channelId;
        /** The rule that chose the mode: request, channel, user or server */
        @Nullable public String modeRule;
        public long durationSec = UNKNOWN;
        public String mode = CutMode.QUICK;
        /** The model this request builds with (the resolved default or the chosen alias); the card shows it while building */
        @Nullable public String model;
        /** The remaining estimate of a Watched build, in seconds */
        public long etaSec = UNKNOWN;
        /** Where a building request stands: transcript, video, grids, describing, model or checking */
        public String stage;
        /** Cut builds ahead of this one for the model; UNKNOWN when it is not queued */
        public int ahead = (int) UNKNOWN;
        /** How far the download ({@code video}) or the analysis ({@code describing}) is, 0 to 1; UNKNOWN when the server does not say */
        public double stageProgress = UNKNOWN;
        @Nullable public Cut cut;

        public boolean isWaiting() {
            return CutState.WAITING.equals(state);
        }

        public boolean isBuilding() {
            return CutState.BUILDING.equals(state) || CutState.NEEDS_TRANSCRIPT.equals(state);
        }

        public boolean isDone() {
            return CutState.READY.equals(state) || CutState.FAILED.equals(state) || "dismissed".equals(state);
        }

        public boolean isReady() {
            return CutState.READY.equals(state) && cut != null;
        }
    }

    //endregion

    //region Processed videos

    /** The state of a caption job, as `GET /v1/jobs` and `GET /v1/processed` report it */
    public static final class JobState {
        public static final String WAITING = "waiting";
        public static final String PROCESSING = "processing";
        public static final String READY = "ready";
        public static final String FAILED = "failed";
        public static final String CANCELLED = "cancelled";

        private JobState() {
        }
    }

    /** One caption job of a processed video */
    public static final class ProcessedCaption {
        public String jobId;
        @Nullable public String lang;
        @Nullable public String translateTo;
        public String state = JobState.WAITING;
        /** 0 to 1: the backend sends a fraction, like `GET /v1/jobs` */
        public double progress;
        @Nullable public String error;
        /** Seconds since the epoch, like the contract's timestamps */
        public double createdAt;
        public double updatedAt;

        public boolean isReady() {
            return JobState.READY.equals(state);
        }
    }

    /** One cut request of a processed video */
    public static final class ProcessedCut {
        public String requestId;
        public String state = CutState.WAITING;
        public String mode = CutMode.QUICK;
        @Nullable public String presetId;
        @Nullable public String presetLabel;
        @Nullable public String prompt;
        @Nullable public String error;
        /** Seconds since the epoch, like the contract's timestamps */
        public double createdAt;
        public double updatedAt;

        public boolean isReady() {
            return CutState.READY.equals(state);
        }
    }

    /** A video the caller recently processed: its caption jobs and cut requests, and whether a summary is stored */
    public static final class ProcessedItem {
        public String videoId;
        @Nullable public String title;
        @Nullable public String thumbnail;
        /** The cached metadata duration in seconds, or UNKNOWN when unknown */
        public long durationSec = UNKNOWN;
        /** The newest change of its caption jobs and cuts, in seconds since the epoch */
        public double updatedAt;
        public boolean summary;
        public List<ProcessedCaption> captions = Collections.emptyList();
        public List<ProcessedCut> cuts = Collections.emptyList();
        /** The film release this id names, as the TV stated it with the cut request; null for a YouTube video */
        @Nullable public UtubotFilmReleases.Facts film;
    }

    /** The answer of `GET /v1/processed`: one item per video, newest last change first */
    public static final class ProcessedList {
        public List<ProcessedItem> videos = Collections.emptyList();
    }

    //endregion

    //region Inbox

    /** The kind of an inbox result (`cut`, `summary`, `research`, `captions`) */
    public static final class InboxKind {
        public static final String CUT = "cut";
        public static final String SUMMARY = "summary";
        public static final String RESEARCH = "research";
        public static final String CAPTIONS = "captions";

        private InboxKind() {
        }
    }

    /**
     * One result of the inbox (`GET /v1/inbox`): a ready cut, a requested summary, a research answer or a ready HQ caption, newest first
     */
    public static final class InboxItem {
        public long id;
        public String videoId;
        public String kind;
        /** The item's identity with its kind and video: the cut's request id, the summary's prompt key, the research's language, the caption's lang */
        public String resultId;
        /** The summary's prompt key, else null */
        @Nullable public String promptKey;
        @Nullable public String title;
        public int lengthS = UNKNOWN;
        /** The preset/prompt label for a cut, else null (research and captions have none; the client derives it) */
        @Nullable public String label;
        /** The video's thumbnail for the tile, else null (see the backend's inbox thumbnail) */
        @Nullable public String thumbnail;
        /** Seconds since the epoch, like the contract's timestamps */
        public double createdAt;
        public boolean read;

        public boolean isRead() {
            return read;
        }
    }

    /** The answer of the old `GET /v1/inbox`: the flat items newest first and the caller's unread count */
    public static final class InboxList {
        public List<InboxItem> items = Collections.emptyList();
        public int unread;

        public int unreadCount() {
            return unread;
        }
    }

    /** A slow-pipeline piece still being made for an Inbox video (`cut`, `captions`, `transcript`) */
    public static final class InboxPending {
        public String kind;
        /** `waiting` or `processing` */
        public String state;
        public float progress;
        @Nullable public String label;
        @Nullable public String mode;
        public double updatedAt;
    }

    /**
     * One tile of the grouped Inbox (`GET /v1/inbox/videos`): all results of one video, the newest result dating it,
     * unread if any result is unread, and what is still being made for the video with its progress.
     */
    public static final class InboxVideo {
        public String videoId;
        @Nullable public String title;
        @Nullable public String channel;
        @Nullable public String thumbnail;
        public int lengthS = UNKNOWN;
        /** The newest result's time, seconds since the epoch */
        public double createdAt;
        /** Any of its results is unread */
        public boolean unread;
        /** Deliberate results first, quick summaries below */
        public List<InboxItem> results = Collections.emptyList();
        /** Still being made: queued/running jobs and waiting/building cuts */
        public List<InboxPending> pending = Collections.emptyList();

        public boolean isUnread() {
            return unread;
        }
    }

    /** The grouped answer of `GET /v1/inbox/videos`: deliberate videos first, summary-only videos below */
    public static final class InboxVideoList {
        public List<InboxVideo> videos = Collections.emptyList();
        public List<InboxVideo> alsoLookedAt = Collections.emptyList();
        /** Number of deliberate tiles with an unread deliberate result; summaries never raise it */
        public int unread;

        public int unreadCount() {
            return unread;
        }
    }

    //endregion

    //region Later shelf

    /** The state of a video in the later shelf (`waiting`, `processing`, `ready`), as `GET /v1/shelf` groups it */
    public static final class ShelfState {
        public static final String WAITING = "waiting";
        public static final String PROCESSING = "processing";
        public static final String READY = "ready";

        private ShelfState() {
        }
    }

    /** One video of the later shelf: its slow work's state and, once ready, the results it has */
    public static final class ShelfVideo {
        public String videoId;
        @Nullable public String title;
        @Nullable public String thumbnail;
        /** The cached metadata duration in seconds, or UNKNOWN when unknown */
        public long durationS = UNKNOWN;
        public String state = ShelfState.WAITING;
        /** 0 to 1: the work's progress while it runs, 0 otherwise */
        public double progress;
        public boolean summary;
        public boolean captions;
        public boolean cuts;
        public boolean research;
        /** The newest change of its slow work, in seconds since the epoch */
        public double updatedAt;

        public boolean isReady() {
            return ShelfState.READY.equals(state);
        }
    }

    /** One group of the later shelf: its state and its videos newest change first */
    public static final class ShelfGroup {
        public String state = ShelfState.WAITING;
        public List<ShelfVideo> videos = Collections.emptyList();
    }

    /** The answer of `GET /v1/shelf`: the waiting, processing and ready groups, in that order */
    public static final class ShelfList {
        public List<ShelfGroup> groups = Collections.emptyList();
    }

    //endregion
}
