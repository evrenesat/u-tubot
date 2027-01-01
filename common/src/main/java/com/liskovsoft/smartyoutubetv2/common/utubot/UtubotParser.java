package com.liskovsoft.smartyoutubetv2.common.utubot;

import androidx.annotation.Nullable;

import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.AutoCutRule;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.AutoCutRules;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.CaptionTrack;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.Captions;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.Flag;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.Inflation;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.Answer;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.BuildResult;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.Cut;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.CutList;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.CutModel;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.CutMode;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.CutPart;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.CutWatched;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.CutPreset;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.CutRequest;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.CutSelection;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.Insight;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.Me;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.OwnCut;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.OwnCuts;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.Prompt;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.PromptList;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.ProcessedCaption;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.ProcessedCut;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.ProcessedItem;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.ProcessedList;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.InboxItem;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.InboxList;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.InboxPending;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.InboxVideo;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.InboxVideoList;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.ShelfGroup;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.ShelfList;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.ShelfVideo;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.PromptSet;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.Summary;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.Transcript;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.Verdict;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.Iterator;
import java.util.List;
import java.util.Map;

/**
 * JSON of the contract to the model objects. Unknown fields are ignored, missing ones keep their defaults.
 */
public final class UtubotParser {
    private static final int PERCENT = 100;

    private UtubotParser() {
    }

    public static List<Verdict> parseAssess(String body) throws JSONException {
        JSONArray results = new JSONObject(body).optJSONArray("results");
        List<Verdict> verdicts = new ArrayList<>();

        if (results == null) {
            return verdicts;
        }

        for (int i = 0; i < results.length(); i++) {
            verdicts.add(parseVerdict(results.getJSONObject(i)));
        }

        return verdicts;
    }

    public static Verdict parseVerdict(JSONObject json) {
        Verdict verdict = new Verdict();
        verdict.videoId = json.optString("video_id", null);
        verdict.status = json.optString("status", verdict.status);
        verdict.action = json.optString("action", verdict.action);
        verdict.markLabel = optString(json, "mark_label");
        verdict.titleQuestion = optString(json, "title_question");
        verdict.answerShort = optString(json, "answer_short");
        verdict.insightReady = json.optBoolean("insight_ready");
        verdict.captionsReady = json.optBoolean("captions_ready");
        JSONArray flags = json.optJSONArray("flags");

        if (flags != null) {
            verdict.flags = new ArrayList<>();

            for (int i = 0; i < flags.length(); i++) {
                JSONObject flagJson = flags.optJSONObject(i);

                if (flagJson == null) {
                    continue;
                }

                Flag flag = new Flag();
                flag.kind = flagJson.optString("kind", null);
                flag.label = optString(flagJson, "label");
                flag.severity = flagJson.optDouble("severity", 0);
                flag.reason = optString(flagJson, "reason");
                verdict.flags.add(flag);
            }
        }

        return verdict;
    }

    public static Insight parseInsight(String body) throws JSONException {
        JSONObject json = new JSONObject(body);
        Insight insight = new Insight();
        insight.videoId = json.optString("video_id", null);
        readAnswer(json, insight);
        insight.titleQuestion = optString(json, "title_question");
        insight.answer = optString(json, "answer");
        insight.answerConfidence = json.optDouble("answer_confidence", 0);
        insight.summary = optString(json, "summary");
        insight.keyPoints = optStrings(json.optJSONArray("key_points"));
        JSONObject inflation = json.optJSONObject("inflation");

        if (inflation != null) {
            insight.inflation = new Inflation();
            insight.inflation.durationSec = inflation.optLong("duration_s");
            insight.inflation.essentialSec = inflation.optLong("essential_s");
            insight.inflation.ratio = inflation.optDouble("ratio", 0);
        }

        return insight;
    }

    public static Summary parseSummary(String body) throws JSONException {
        JSONObject json = new JSONObject(body);
        Summary summary = new Summary();
        summary.videoId = json.optString("video_id", null);
        summary.prompt = optString(json, "prompt");
        summary.text = optString(json, "text");
        readAnswer(json, summary);
        return summary;
    }

    /**
     * The fields every answer has: the status, the error, the source and what it says about the transcript
     */
    private static void readAnswer(JSONObject json, Answer answer) {
        answer.status = json.optString("status", answer.status);
        answer.error = optString(json, "error");
        answer.source = optString(json, "source");
        answer.transcriptStatus = optString(json, "transcript_status");
        // The offer comes with a video without captions; a failed answer carries it when a transcription may be tried again
        answer.canTranscribe = json.optBoolean("can_transcribe", answer.needsTranscript());
        answer.message = optString(json, "message");
        answer.reason = optString(json, "reason");
        answer.estimateSec = optSeconds(json, "estimate_s");
        answer.retryAfterSec = optSeconds(json, "retry_after_s");
        answer.progressPercent = optPercent(json, "progress");
    }

    public static Transcript parseTranscript(String body) throws JSONException {
        JSONObject json = new JSONObject(body);
        Transcript transcript = new Transcript();
        transcript.videoId = json.optString("video_id", null);
        String status = optString(json, "transcript_status");
        transcript.status = status != null ? status : json.optString("status", transcript.status);
        transcript.progressPercent = optPercent(json, "progress");
        transcript.estimateSec = optSeconds(json, "estimate_s");
        transcript.error = optString(json, "error");
        return transcript;
    }

    public static PromptList parsePrompts(String body) throws JSONException {
        JSONObject json = new JSONObject(body);
        PromptList list = new PromptList();
        list.defaultKey = optString(json, "default");
        list.panelDefaultKey = optString(json, "panel_default");
        JSONArray sets = json.optJSONArray("sets");

        if (sets == null) {
            return list;
        }

        for (int i = 0; i < sets.length(); i++) {
            list.sets.add(parsePromptSet(sets.getJSONObject(i)));
        }

        return list;
    }

    public static PromptSet parsePromptSet(JSONObject json) {
        PromptSet set = new PromptSet();
        set.id = json.optString("id", null);
        set.name = json.optString("name", set.id);
        set.version = optString(json, "version");
        set.sourceUrl = optString(json, "source_url");
        JSONArray prompts = json.optJSONArray("prompts");

        if (prompts == null) {
            return set;
        }

        for (int i = 0; i < prompts.length(); i++) {
            JSONObject promptJson = prompts.optJSONObject(i);

            if (promptJson == null) {
                continue;
            }

            Prompt prompt = new Prompt();
            prompt.id = promptJson.optString("id", null);
            prompt.key = promptJson.optString("key", set.id + "/" + prompt.id);
            prompt.label = promptJson.optString("label", prompt.id);
            prompt.isDefault = promptJson.optBoolean("default");
            set.prompts.add(prompt);
        }

        return set;
    }

    public static PromptSet parseImportedSet(String body) throws JSONException {
        return parsePromptSet(new JSONObject(body));
    }

    public static Captions parseCaptions(String body) throws JSONException {
        JSONObject json = new JSONObject(body);
        Captions captions = new Captions();
        captions.status = json.optString("status", captions.status);
        captions.progress = json.optDouble("progress", 0);
        JSONArray tracks = json.optJSONArray("tracks");

        if (tracks != null) {
            captions.tracks = new ArrayList<>();

            for (int i = 0; i < tracks.length(); i++) {
                JSONObject trackJson = tracks.optJSONObject(i);

                if (trackJson == null) {
                    continue;
                }

                CaptionTrack track = new CaptionTrack();
                track.lang = trackJson.optString("lang", null);
                track.label = trackJson.optString("label", track.lang);
                track.url = trackJson.optString("url", null);
                track.speakers = trackJson.optInt("speakers");

                if (track.url != null) {
                    captions.tracks.add(track);
                }
            }
        }

        return captions;
    }

    public static Me parseMe(String body) throws JSONException {
        JSONObject json = new JSONObject(body);
        Me me = new Me();
        me.user = json.optString("user", null);
        JSONObject features = json.optJSONObject("features");

        if (features != null) {
            me.assess = features.optBoolean("assess");
            me.insight = features.optBoolean("insight");
            me.captions = features.optBoolean("captions");
            me.cuts = features.optBoolean("cuts");
        }

        return me;
    }

    //region Director's cuts

    public static CutList parseCuts(String body) throws JSONException {
        JSONObject json = new JSONObject(body);
        CutList list = new CutList();
        list.configured = json.optBoolean("configured");
        list.defaultMode = json.optString("default_mode", CutMode.QUICK);
        JSONArray modes = json.optJSONArray("modes");

        if (modes != null) {
            List<CutMode> parsedModes = new ArrayList<>();

            for (int i = 0; i < modes.length(); i++) {
                JSONObject modeJson = modes.optJSONObject(i);

                if (modeJson == null) {
                    continue;
                }

                CutMode mode = new CutMode();
                mode.id = modeJson.optString("id", null);
                mode.label = modeJson.optString("label", mode.id);
                mode.defaultMode = modeJson.optBoolean("default");
                mode.available = modeJson.optBoolean("available", true);
                mode.reason = optString(modeJson, "reason");
                mode.etaSec = optSeconds(modeJson, "eta_s");
                if (mode.id != null) {
                    parsedModes.add(mode);
                }
            }

            list.modes = parsedModes;
        }

        list.modeRule = optString(json, "mode_rule");
        list.channelId = optString(json, "channel_id");
        list.channelName = optString(json, "channel_name");
        list.channelMode = optString(json, "channel_mode");
        list.suggestedPreset = optString(json, "suggested_preset");
        JSONArray presets = json.optJSONArray("presets");

        if (presets != null) {
            List<CutPreset> parsed = new ArrayList<>();

            for (int i = 0; i < presets.length(); i++) {
                JSONObject presetJson = presets.optJSONObject(i);

                if (presetJson == null) {
                    continue;
                }

                String id = presetJson.optString("id", null);
                String label = presetJson.optString("label", id);
                CutPreset preset = parsePresetState(presetJson, id, label);
                preset.suggested = presetJson.optBoolean("suggested");
                JSONObject byMode = presetJson.optJSONObject("by_mode");

                if (byMode != null) {
                    Map<String, CutPreset> parsedByMode = new HashMap<>();
                    Iterator<String> modeIds = byMode.keys();
                    while (modeIds.hasNext()) {
                        String modeId = modeIds.next();
                        JSONObject modeJson = byMode.optJSONObject(modeId);
                        if (modeJson != null) {
                            CutPreset modePreset = parsePresetState(modeJson, id, label);
                            modePreset.suggested = preset.suggested;
                            parsedByMode.put(modeId, modePreset);
                        }
                    }
                    preset.byMode = parsedByMode;
                }

                if (preset.id != null) {
                    parsed.add(preset);
                }
            }

            list.presets = parsed;
        }

        JSONArray models = json.optJSONArray("models");

        if (models != null) {
            List<CutModel> parsedModels = new ArrayList<>();

            for (int i = 0; i < models.length(); i++) {
                JSONObject modelJson = models.optJSONObject(i);

                if (modelJson == null) {
                    continue;
                }

                CutModel model = new CutModel();
                model.id = modelJson.optString("id", null);
                model.label = modelJson.optString("label", model.id);
                model.local = modelJson.optBoolean("local");
                model.isDefault = modelJson.optBoolean("default");
                if (model.id != null) {
                    parsedModels.add(model);
                }
            }

            list.models = parsedModels;
        }

        JSONObject selectionJson = json.optJSONObject("selection");

        if (selectionJson != null) {
            CutSelection selection = new CutSelection();
            selection.source = selectionJson.optString("source", null);
            selection.off = selectionJson.optBoolean("off");
            selection.presetId = optString(selectionJson, "preset_id");
            selection.requestId = optString(selectionJson, "request_id");
            selection.state = selectionJson.optString("state", UtubotModels.CutState.NONE);
            selection.cut = parseCut(selectionJson.optJSONObject("cut"));
            list.selection = selection;
        }

        return list;
    }

    private static CutPreset parsePresetState(JSONObject json, @Nullable String id, @Nullable String label) {
        CutPreset preset = new CutPreset();
        preset.id = id;
        preset.label = label != null ? label : id;
        preset.state = json.optString("state", UtubotModels.CutState.NONE);
        preset.requestId = optString(json, "request_id");
        preset.error = optString(json, "error");
        preset.ahead = json.optInt("ahead", (int) UtubotModels.UNKNOWN);
        preset.cut = parseCut(json.optJSONObject("cut"));
        JSONObject adjust = json.optJSONObject("adjust_from");

        if (adjust != null && optString(adjust, "video_id") != null) {
            preset.adjustFromVideoId = optString(adjust, "video_id");
            preset.adjustFromRelease = optString(adjust, "release");
        }

        return preset;
    }

    public static AutoCutRules parseAutoCutRules(String body) throws JSONException {
        JSONObject json = new JSONObject(body);
        AutoCutRules rules = new AutoCutRules();
        rules.trailer = json.optBoolean("trailer", true);
        JSONArray presets = json.optJSONArray("presets");

        for (int i = 0; presets != null && i < presets.length(); i++) {
            JSONObject item = presets.optJSONObject(i);

            if (item != null) {
                CutPreset preset = new CutPreset();
                preset.id = item.optString("id", null);
                preset.label = item.optString("label", preset.id);
                rules.presets.add(preset);
            }
        }

        JSONArray channels = json.optJSONArray("channels");

        for (int i = 0; channels != null && i < channels.length(); i++) {
            JSONObject item = channels.optJSONObject(i);

            if (item == null) {
                continue;
            }

            AutoCutRule rule = new AutoCutRule();
            rule.channelId = item.optString("channel_id", null);
            rule.channelName = optString(item, "channel_name");
            JSONArray ids = item.optJSONArray("presets");

            for (int j = 0; ids != null && j < ids.length(); j++) {
                rule.presets.add(ids.optString(j));
            }

            if (rule.channelId != null) {
                rules.channels.add(rule);
            }
        }

        return rules;
    }

    public static OwnCuts parseOwnCuts(String body) throws JSONException {
        JSONObject json = new JSONObject(body);
        OwnCuts out = new OwnCuts();
        out.cuts = parseOwnCutList(json.optJSONArray("cuts"));
        out.elsewhere = parseOwnCutList(json.optJSONArray("elsewhere"));
        return out;
    }

    private static List<OwnCut> parseOwnCutList(@Nullable JSONArray array) {
        List<OwnCut> list = new ArrayList<>();

        for (int i = 0; array != null && i < array.length(); i++) {
            JSONObject json = array.optJSONObject(i);

            if (json == null) {
                continue;
            }

            OwnCut cut = new OwnCut();
            cut.key = json.optString("key", null);
            cut.name = json.optString("name", "");
            cut.prompt = json.optString("prompt", "");
            cut.state = json.optString("state", cut.state);
            cut.requestId = optString(json, "request_id");
            cut.videoId = optString(json, "video_id");
            cut.title = optString(json, "title");
            cut.error = optString(json, "error");
            cut.ahead = json.optInt("ahead", (int) UtubotModels.UNKNOWN);
            cut.keptS = json.has("kept_s") && !json.isNull("kept_s") ? json.optDouble("kept_s", UtubotModels.UNKNOWN) : UtubotModels.UNKNOWN;
            cut.parts = json.optInt("parts");
            cut.titles = json.optInt("titles");
            cut.cut = parseCut(json.optJSONObject("cut"));

            if (cut.key != null) {
                list.add(cut);
            }
        }

        return list;
    }

    /** The answer of "Build selected": the keys that were queued and the ones that were refused */
    public static BuildResult parseOwnCutsBuild(String body) throws JSONException {
        JSONArray array = new JSONObject(body).optJSONArray("results");
        BuildResult result = new BuildResult();

        for (int i = 0; array != null && i < array.length(); i++) {
            JSONObject json = array.optJSONObject(i);

            if (json == null) {
                continue;
            }

            if (json.optString("error", "").isEmpty()) {
                result.queued++;
                String requestId = optString(json, "request_id");

                if (requestId != null) {
                    result.requestIds.add(requestId);
                }
            } else {
                result.refused++;
                result.firstError = result.firstError != null ? result.firstError : json.optString("error");
            }
        }

        return result;
    }

    public static CutRequest parseCutRequest(String body) throws JSONException {
        JSONObject json = new JSONObject(body);
        CutRequest request = new CutRequest();
        // the answer of a create is {"request_id", ...}, the request document carries "id"
        request.id = optString(json, "request_id");
        request.id = request.id != null ? request.id : json.optString("id", null);
        request.videoId = json.optString("video_id", null);
        request.state = json.optString("state", request.state);
        request.source = optString(json, "source");
        request.presetId = optString(json, "preset_id");
        request.prompt = optString(json, "prompt");
        request.error = optString(json, "error");
        request.title = optString(json, "title");
        request.channel = optString(json, "channel");
        request.channelId = optString(json, "channel_id");
        request.modeRule = optString(json, "mode_rule");
        request.durationSec = optSeconds(json, "duration_s") == UtubotModels.UNKNOWN ? UtubotModels.UNKNOWN : json.optLong("duration_s", UtubotModels.UNKNOWN);
        request.mode = json.optString("mode", CutMode.QUICK);
        request.model = optString(json, "model");
        request.etaSec = optSeconds(json, "eta_s");
        request.stage = optString(json, "stage");
        request.ahead = json.optInt("ahead", (int) UtubotModels.UNKNOWN);
        request.stageProgress = json.optDouble("stage_progress", UtubotModels.UNKNOWN);
        request.cut = parseCut(json.optJSONObject("cut"));
        return request;
    }

    @Nullable
    public static Cut parseCut(@Nullable JSONObject json) {
        if (json == null) {
            return null;
        }

        Cut cut = new Cut();
        cut.videoId = json.optString("video_id", null);
        cut.durationMs = json.optLong("duration_ms", UtubotModels.UNKNOWN);
        cut.label = optString(json, "label");
        cut.summary = optString(json, "summary");
        cut.keptMs = json.optLong("kept_ms", UtubotModels.UNKNOWN);
        cut.transcriptHash = optString(json, "transcript_hash");
        cut.presetId = optString(json, "preset_id");
        cut.model = optString(json, "model");
        cut.mode = json.optString("mode", CutMode.QUICK);
        JSONObject watchedJson = json.optJSONObject("watched");
        if (watchedJson != null) {
            CutWatched watched = new CutWatched();
            watched.grids = watchedJson.optInt("grids", UtubotModels.UNKNOWN);
            watched.model = optString(watchedJson, "model");
            watched.partial = watchedJson.optBoolean("partial");
            watched.coarse = watchedJson.optBoolean("coarse");
            cut.watched = watched;
        }
        cut.builtAt = optString(json, "built_at");
        cut.parts = parseParts(json.optJSONArray("parts"));
        cut.skipRangesMs = parseSkipRanges(json.optJSONArray("skip_ranges_ms"));
        return cut;
    }

    private static List<CutPart> parseParts(@Nullable JSONArray array) {
        if (array == null) {
            return Collections.emptyList();
        }

        List<CutPart> parts = new ArrayList<>();

        for (int i = 0; i < array.length(); i++) {
            JSONObject partJson = array.optJSONObject(i);

            if (partJson == null) {
                continue;
            }

            CutPart part = new CutPart();
            part.label = optString(partJson, "label");
            part.startMs = partJson.optLong("start_ms", 0);
            part.endMs = partJson.optLong("end_ms", 0);
            parts.add(part);
        }

        return parts;
    }

    private static List<long[]> parseSkipRanges(@Nullable JSONArray array) {
        if (array == null) {
            return Collections.emptyList();
        }

        List<long[]> ranges = new ArrayList<>();

        for (int i = 0; i < array.length(); i++) {
            JSONArray range = array.optJSONArray(i);

            if (range != null && range.length() >= 2) {
                ranges.add(new long[]{range.optLong(0), range.optLong(1)});
            }
        }

        return ranges;
    }

    //endregion

    //region Processed videos

    /**
     * The caller's recently processed videos (`GET /v1/processed`): one item per video, newest first
     */
    public static ProcessedList parseProcessed(String body) throws JSONException {
        JSONObject json = new JSONObject(body);
        ProcessedList list = new ProcessedList();
        JSONArray videos = json.optJSONArray("videos");

        if (videos != null) {
            List<ProcessedItem> parsed = new ArrayList<>();

            for (int i = 0; i < videos.length(); i++) {
                JSONObject videoJson = videos.optJSONObject(i);

                if (videoJson == null) {
                    continue;
                }

                String videoId = videoJson.optString("video_id", null);

                if (videoId == null) {
                    continue;
                }

                ProcessedItem item = new ProcessedItem();
                item.videoId = videoId;
                item.title = optString(videoJson, "title");
                item.thumbnail = optString(videoJson, "thumbnail");
                item.durationSec = optSeconds(videoJson, "duration_s") == UtubotModels.UNKNOWN
                        ? UtubotModels.UNKNOWN
                        : videoJson.optLong("duration_s", UtubotModels.UNKNOWN);
                item.updatedAt = videoJson.optDouble("updated_at", 0);
                item.summary = videoJson.optBoolean("summary");
                item.captions = parseProcessedCaptions(videoJson.optJSONArray("captions"));
                item.cuts = parseProcessedCuts(videoJson.optJSONArray("cuts"));
                item.film = parseProcessedFilm(videoId, videoJson.optJSONObject("film"));
                parsed.add(item);
            }

            list.videos = parsed;
        }

        return list;
    }

    @Nullable
    private static UtubotFilmReleases.Facts parseProcessedFilm(String videoId, @Nullable JSONObject film) {
        if (film == null || film.optString("file_name").isEmpty()) {
            return null;
        }

        return UtubotFilmReleases.Facts.fromBackend(videoId, film.optString("progress_id"), film.optString("type"), film.optString("title_id"),
                film.optString("name"), optString(film, "poster"), film.optInt("season"), film.optInt("episode"), film.optString("file_name"),
                film.optLong("stream_size"));
    }

    private static List<ProcessedCaption> parseProcessedCaptions(@Nullable JSONArray array) {
        if (array == null) {
            return Collections.emptyList();
        }

        List<ProcessedCaption> captions = new ArrayList<>();

        for (int i = 0; i < array.length(); i++) {
            JSONObject json = array.optJSONObject(i);

            if (json == null) {
                continue;
            }

            String jobId = json.optString("job_id", null);

            if (jobId == null) {
                continue;
            }

            ProcessedCaption caption = new ProcessedCaption();
            caption.jobId = jobId;
            caption.lang = optString(json, "lang");
            caption.translateTo = optString(json, "translate_to");
            caption.state = json.optString("state", caption.state);
            caption.progress = json.optDouble("progress", caption.progress);
            caption.error = optString(json, "error");
            caption.createdAt = json.optDouble("created_at", caption.createdAt);
            caption.updatedAt = json.optDouble("updated_at", caption.updatedAt);
            captions.add(caption);
        }

        return captions;
    }

    private static List<ProcessedCut> parseProcessedCuts(@Nullable JSONArray array) {
        if (array == null) {
            return Collections.emptyList();
        }

        List<ProcessedCut> cuts = new ArrayList<>();

        for (int i = 0; i < array.length(); i++) {
            JSONObject json = array.optJSONObject(i);

            if (json == null) {
                continue;
            }

            String requestId = optString(json, "request_id");

            if (requestId == null) {
                continue;
            }

            ProcessedCut cut = new ProcessedCut();
            cut.requestId = requestId;
            cut.state = json.optString("state", cut.state);
            cut.mode = json.optString("mode", CutMode.QUICK);
            cut.presetId = optString(json, "preset_id");
            cut.presetLabel = optString(json, "preset_label");
            cut.prompt = optString(json, "prompt");
            cut.error = optString(json, "error");
            cut.createdAt = json.optDouble("created_at", cut.createdAt);
            cut.updatedAt = json.optDouble("updated_at", cut.updatedAt);
            cuts.add(cut);
        }

        return cuts;
    }

    //endregion

    //region Inbox

    /**
     * The caller's results (`GET /v1/inbox`): one item per result, newest first, with the unread count
     */
    public static InboxList parseInbox(String body) throws JSONException {
        JSONObject json = new JSONObject(body);
        InboxList list = new InboxList();
        JSONArray items = json.optJSONArray("items");

        if (items != null) {
            List<InboxItem> parsed = new ArrayList<>();

            for (int i = 0; i < items.length(); i++) {
                JSONObject itemJson = items.optJSONObject(i);

                if (itemJson == null) {
                    continue;
                }

                String videoId = itemJson.optString("video_id", null);

                if (videoId == null) {
                    continue;
                }

                parsed.add(parseInboxItem(itemJson));
            }

            list.items = parsed;
        }

        list.unread = json.optInt("unread", 0);

        return list;
    }

    /**
     * The grouped inbox (`GET /v1/inbox/videos`): one tile per video, deliberate videos first, summary-only videos below
     */
    public static InboxVideoList parseInboxVideos(String body) throws JSONException {
        JSONObject json = new JSONObject(body);
        InboxVideoList list = new InboxVideoList();
        list.videos = parseInboxVideos(json.optJSONArray("videos"));
        list.alsoLookedAt = parseInboxVideos(json.optJSONArray("also_looked_at"));
        list.unread = json.optInt("unread", 0);

        return list;
    }

    private static List<InboxVideo> parseInboxVideos(@Nullable JSONArray array) {
        List<InboxVideo> parsed = new ArrayList<>();

        if (array == null) {
            return parsed;
        }

        for (int i = 0; i < array.length(); i++) {
            JSONObject tileJson = array.optJSONObject(i);

            if (tileJson == null) {
                continue;
            }

            String videoId = tileJson.optString("video_id", null);

            if (videoId == null) {
                continue;
            }

            InboxVideo tile = new InboxVideo();
            tile.videoId = videoId;
            tile.title = optString(tileJson, "title");
            tile.channel = optString(tileJson, "channel");
            tile.thumbnail = optString(tileJson, "thumbnail");
            tile.lengthS = tileJson.optInt("length_s", UtubotModels.UNKNOWN);
            tile.createdAt = tileJson.optDouble("created_at", 0);
            tile.unread = tileJson.optBoolean("unread", false);
            tile.results = parseInboxResults(tileJson.optJSONArray("results"));
            tile.pending = parseInboxPending(tileJson.optJSONArray("pending"));
            parsed.add(tile);
        }

        return parsed;
    }

    private static List<InboxItem> parseInboxResults(@Nullable JSONArray array) {
        List<InboxItem> parsed = new ArrayList<>();

        if (array == null) {
            return parsed;
        }

        for (int i = 0; i < array.length(); i++) {
            JSONObject itemJson = array.optJSONObject(i);

            if (itemJson != null) {
                parsed.add(parseInboxItem(itemJson));
            }
        }

        return parsed;
    }

    private static List<InboxPending> parseInboxPending(@Nullable JSONArray array) {
        List<InboxPending> parsed = new ArrayList<>();

        if (array == null) {
            return parsed;
        }

        for (int i = 0; i < array.length(); i++) {
            JSONObject pendingJson = array.optJSONObject(i);

            if (pendingJson == null) {
                continue;
            }

            InboxPending pending = new InboxPending();
            pending.kind = pendingJson.optString("kind", null);
            pending.state = pendingJson.optString("state", null);
            pending.progress = (float) pendingJson.optDouble("progress", 0);
            pending.label = optString(pendingJson, "label");
            pending.mode = optString(pendingJson, "mode");
            pending.updatedAt = pendingJson.optDouble("updated_at", 0);
            parsed.add(pending);
        }

        return parsed;
    }

    private static InboxItem parseInboxItem(JSONObject itemJson) {
        InboxItem item = new InboxItem();
        item.id = itemJson.optLong("id", 0);
        item.videoId = itemJson.optString("video_id", null);
        item.kind = itemJson.optString("kind", null);
        item.resultId = optString(itemJson, "result_id");
        item.promptKey = optString(itemJson, "prompt_key");
        item.title = optString(itemJson, "title");
        item.lengthS = itemJson.optInt("length_s", UtubotModels.UNKNOWN);
        item.label = optString(itemJson, "label");
        item.thumbnail = optString(itemJson, "thumbnail");
        item.createdAt = itemJson.optDouble("created_at", 0);
        item.read = itemJson.optBoolean("read", false);

        return item;
    }

    //endregion

    //region Later shelf

    /**
     * The caller's slow pipeline (`GET /v1/shelf`): the waiting, processing and ready groups, in that order
     */
    public static ShelfList parseShelf(String body) throws JSONException {
        JSONObject json = new JSONObject(body);
        ShelfList list = new ShelfList();
        JSONArray groups = json.optJSONArray("groups");

        if (groups != null) {
            List<ShelfGroup> parsed = new ArrayList<>();

            for (int i = 0; i < groups.length(); i++) {
                JSONObject groupJson = groups.optJSONObject(i);

                if (groupJson == null) {
                    continue;
                }

                ShelfGroup group = new ShelfGroup();
                group.state = groupJson.optString("state", group.state);
                JSONArray videos = groupJson.optJSONArray("videos");

                if (videos != null) {
                    List<ShelfVideo> parsedVideos = new ArrayList<>();

                    for (int j = 0; j < videos.length(); j++) {
                        JSONObject videoJson = videos.optJSONObject(j);

                        if (videoJson == null) {
                            continue;
                        }

                        String videoId = videoJson.optString("video_id", null);

                        if (videoId == null) {
                            continue;
                        }

                        ShelfVideo video = new ShelfVideo();
                        video.videoId = videoId;
                        video.title = optString(videoJson, "title");
                        video.thumbnail = optString(videoJson, "thumbnail");
                        video.durationS = optSeconds(videoJson, "duration_s");
                        video.state = videoJson.optString("state", group.state);
                        video.progress = videoJson.optDouble("progress", 0);
                        video.summary = videoJson.optBoolean("summary", false);
                        video.captions = videoJson.optBoolean("captions", false);
                        video.cuts = videoJson.optBoolean("cuts", false);
                        video.research = videoJson.optBoolean("research", false);
                        video.updatedAt = videoJson.optDouble("updated_at", 0);
                        parsedVideos.add(video);
                    }

                    group.videos = parsedVideos;
                }

                parsed.add(group);
            }

            list.groups = parsed;
        }

        return list;
    }

    //endregion

    @Nullable
    private static String optString(JSONObject json, String key) {
        return json.isNull(key) ? null : json.optString(key, null);
    }

    /**
     * @return the whole seconds of a number field, {@link UtubotModels#UNKNOWN} when it is missing, null or not a positive number
     */
    private static int optSeconds(JSONObject json, String key) {
        double value = json.isNull(key) ? Double.NaN : json.optDouble(key, Double.NaN);

        return Double.isNaN(value) || value <= 0 ? UtubotModels.UNKNOWN : (int) Math.ceil(value);
    }

    /**
     * @return a progress as 0 to 100: the backend sends a fraction (0.0 to 1.0); a number above 1 is taken as a percentage already
     */
    private static int optPercent(JSONObject json, String key) {
        double value = json.isNull(key) ? Double.NaN : json.optDouble(key, Double.NaN);

        if (Double.isNaN(value) || value < 0) {
            return UtubotModels.UNKNOWN;
        }

        double percent = value <= 1.0 ? value * PERCENT : value;

        return (int) Math.min(PERCENT, Math.round(percent));
    }

    private static List<String> optStrings(@Nullable JSONArray array) {
        List<String> result = new ArrayList<>();

        if (array != null) {
            for (int i = 0; i < array.length(); i++) {
                result.add(array.optString(i));
            }
        }

        return result;
    }
}
