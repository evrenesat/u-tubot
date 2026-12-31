package com.liskovsoft.smartyoutubetv2.common.utubot;

import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Set;

public final class UtubotRowMerge {
    public static final int MAX_ROW_VIDEOS = 40;
    public static final int MAX_GRID_VIDEOS = 200;
    public static final int KEEP_AFTER_SELECTED = 12;

    private UtubotRowMerge() {
    }

    public static String key(String videoId, String playlistId, String channelId, String reloadPageKey) {
        if (isNotEmpty(videoId)) {
            return "v:" + videoId;
        }
        if (isNotEmpty(playlistId)) {
            return "p:" + playlistId;
        }
        if (isNotEmpty(channelId)) {
            return "c:" + channelId;
        }
        if (isNotEmpty(reloadPageKey)) {
            return "r:" + reloadPageKey;
        }

        return null;
    }

    public static final class Plan {
        public final int[] fresh;
        public final int keep;

        public Plan(int[] fresh, int keep) {
            this.fresh = fresh;
            this.keep = keep;
        }
    }

    public static Plan plan(List<String> shownKeys, List<String> newKeys, int selectedIndex, int max) {
        Set<String> shown = new HashSet<>(shownKeys);
        Set<String> seen = new HashSet<>();
        List<Integer> fresh = new ArrayList<>();

        for (int i = 0; i < newKeys.size(); i++) {
            String key = newKeys.get(i);

            if (key == null) {
                if (shownKeys.isEmpty()) {
                    fresh.add(i);
                }
                continue;
            }

            if (shown.contains(key) || !seen.add(key)) {
                continue;
            }

            fresh.add(i);
        }

        int keep = shownKeys.size();

        if (fresh.size() + keep > max) {
            keep = Math.max(max - fresh.size(),
                    Math.min(keep, Math.max(selectedIndex, 0) + 1 + KEEP_AFTER_SELECTED));
            keep = Math.max(0, Math.min(keep, shownKeys.size()));
        }

        int[] indexes = new int[fresh.size()];

        for (int i = 0; i < fresh.size(); i++) {
            indexes[i] = fresh.get(i);
        }

        return new Plan(indexes, keep);
    }

    private static boolean isNotEmpty(String value) {
        return value != null && !value.isEmpty();
    }
}
