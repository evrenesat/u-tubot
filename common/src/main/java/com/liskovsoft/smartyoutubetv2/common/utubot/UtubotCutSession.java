package com.liskovsoft.smartyoutubetv2.common.utubot;

import java.util.Map;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;

/**
 * The id a cut model call carries as {@code x-session-id}: one stable value per video, so every model call of that
 * video's cut (map/reduce excerpts, repair rounds, several presets) shares the model's session and prompt cache.
 */
public final class UtubotCutSession {
    private static final Map<String, String> ids = new ConcurrentHashMap<>();

    private UtubotCutSession() {
    }

    /** One id for the video's cut calls, generated once and reused for the app's lifetime */
    public static String idFor(String videoId) {
        return videoId == null ? null : ids.computeIfAbsent(videoId, id -> UUID.randomUUID().toString());
    }
}
