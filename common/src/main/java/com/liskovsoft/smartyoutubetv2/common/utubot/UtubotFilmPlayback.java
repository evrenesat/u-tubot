package com.liskovsoft.smartyoutubetv2.common.utubot;

import java.util.Arrays;
import java.util.Collections;
import java.util.LinkedHashSet;
import java.util.Set;

/**
 * Which advanced playback options a direct film stream (a progressive or MKV stream from a real-debrid link) can use, and which are YouTube
 * only and make no sense for it. The film's settings dialog (the quality button of the player) hides the YouTube-only ones (issue #309 items 3
 * and 4). The keys match the categories {@link com.liskovsoft.smartyoutubetv2.common.app.models.playback.controllers.HQDialogController} adds.
 */
public final class UtubotFilmPlayback {
    private UtubotFilmPlayback() {
    }

    /** The film's settings categories that target YouTube only: formats/codecs/itags or the network, nothing for a progressive stream */
    public static final Set<String> YOUTUBE_ONLY = Collections.unmodifiableSet(new LinkedHashSet<>(Arrays.asList(
            "audio-language",  // a global language list, not the file's real audio tracks (item 4)
            "presets",         // video quality presets tied to YouTube itags (item 3)
            "network-engine"   // YouTube's network engine (item 3)
    )));

    /** True when the option is YouTube only and should be hidden for a film that plays a direct stream */
    public static boolean isYouTubeOnly(String optionKey) {
        return YOUTUBE_ONLY.contains(optionKey);
    }
}
