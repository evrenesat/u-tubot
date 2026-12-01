package com.liskovsoft.smartyoutubetv2.common.utubot;

import androidx.annotation.Nullable;

import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.Summary;

import java.util.LinkedHashMap;
import java.util.Map;

/**
 * The ready summaries of this session, by video and prompt key. Eviction rules:
 * <ul>
 * <li>size: the least recently used entry is dropped beyond {@link #MAX_ENTRIES} (a hit counts as a use);</li>
 * <li>Retry: the user's Retry drops every summary of its video before asking again ({@link #removeVideo});</li>
 * <li>prompt change: an import, a refresh or a default change of the prompt sets clears everything ({@link #clear});</li>
 * <li>connection change: a new backend or token clears everything ({@link #clear}).</li>
 * <li>settings change: a move of the user's settings version on the server, for any setting, clears everything ({@link #clear});
 * the TV sees it as a move of the settings version ({@code UtubotSettingsSync}), which over-evicts safely.</li>
 * </ul>
 * The key is the video and the prompt key, not the prompt's content hash. That holds because the TV has no edit path for a prompt:
 * an edited prompt reaches it through an import, a refresh or a default change, which all clear. A new edit path must clear too.
 * Only a ready answer that is not a transcript state is kept: the others are the answer of the moment.
 */
public class SummaryCache {
    public static final int MAX_ENTRIES = 500;
    private final Map<String, Summary> mEntries;

    public SummaryCache(int maxEntries) {
        mEntries = new LinkedHashMap<String, Summary>(16, 0.75f, true) {
            @Override
            protected boolean removeEldestEntry(Map.Entry<String, Summary> eldest) {
                return size() > maxEntries;
            }
        };
    }

    public static String keyOf(String videoId, @Nullable String promptKey) {
        return videoId + "|" + (promptKey != null ? promptKey : "");
    }

    @Nullable
    public synchronized Summary get(String videoId, @Nullable String promptKey) {
        return mEntries.get(keyOf(videoId, promptKey));
    }

    public synchronized void put(String videoId, @Nullable String promptKey, Summary summary) {
        if (summary != null && summary.isReady() && !summary.isTransient()) {
            mEntries.put(keyOf(videoId, promptKey), summary);
        }
    }

    public synchronized void removeVideo(String videoId) {
        String prefix = videoId + "|";
        mEntries.keySet().removeIf(key -> key.startsWith(prefix));
    }

    public synchronized void clear() {
        mEntries.clear();
    }

    public synchronized int size() {
        return mEntries.size();
    }
}
