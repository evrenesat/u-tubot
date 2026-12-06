package com.liskovsoft.smartyoutubetv2.common.utubot;

import androidx.annotation.Nullable;

import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;

/**
 * Which sidebar sections the viewer no longer uses (UTB-859). A section is hidden behind the More item when it hasn't been opened
 * for longer than the setting's days, counted from the later of its first sight and its last use. Pure rules: the clock is passed
 * in, nothing here is Android.
 */
public final class UtubotSidebarUsage {
    /** The sidebar's More item and, expanded, its Less item: not sections, negative ids no section or pinned item has */
    public static final int MORE_ID = -2;
    public static final int LESS_ID = -3;
    /** The setting's choices in days. 0 is Off: the feature is disabled and nothing is hidden */
    public static final int[] HIDE_AFTER_DAYS_CHOICES = {0, 1, 2, 3, 7, 14, 30, 60};
    public static final int DEFAULT_HIDE_AFTER_DAYS = 14;
    /** The most recently used sections that stay visible, however old they are */
    public static final int MIN_RECENT_VISIBLE = 3;
    public static final long DAY_MS = 24L * 60 * 60 * 1000;

    private final Map<Integer, Usage> mUsage = new HashMap<>();

    /** The use of one section: when it was first seen, when it was last opened and how many times */
    public static final class Usage {
        public final long firstSeenMs;
        public final long lastUsedMs;
        public final int count;

        Usage(long firstSeenMs, long lastUsedMs, int count) {
            this.firstSeenMs = firstSeenMs;
            this.lastUsedMs = lastUsedMs;
            this.count = count;
        }

        long lastActivityMs() {
            return Math.max(lastUsedMs, firstSeenMs);
        }
    }

    /**
     * A section the sidebar shows for the first time counts from now: nothing is hidden for the first period of a new install
     */
    public void markSeen(int sectionId, long nowMs) {
        if (!mUsage.containsKey(sectionId)) {
            mUsage.put(sectionId, new Usage(nowMs, nowMs, 0));
        }
    }

    public void recordUse(int sectionId, long nowMs) {
        Usage old = mUsage.get(sectionId);
        long firstSeen = old != null ? old.firstSeenMs : nowMs;
        int count = old != null ? old.count : 0;
        mUsage.put(sectionId, new Usage(firstSeen, nowMs, count + 1));
    }

    @Nullable
    public Usage getUsage(int sectionId) {
        return mUsage.get(sectionId);
    }

    public void clear() {
        mUsage.clear();
    }

    public boolean isEmpty() {
        return mUsage.isEmpty();
    }

    /**
     * The sections hidden by use. Protected ones are never hidden: the pinned ids (Search, Settings, the section open and the one
     * focused) and the most recently used sections, at least MIN_RECENT_VISIBLE of them. The pinned ids don't count as recent.
     *
     * @param sectionIds the enabled sections in sidebar order
     * @param protectedIds the ids never hidden
     * @param hideAfterDays the setting; 0 hides nothing
     */
    public Set<Integer> hiddenIds(List<Integer> sectionIds, Set<Integer> protectedIds, int hideAfterDays, long nowMs) {
        Set<Integer> hidden = new HashSet<>();

        if (hideAfterDays <= 0 || sectionIds.isEmpty()) {
            return hidden;
        }

        for (int id : sectionIds) {
            markSeen(id, nowMs);
        }

        Set<Integer> kept = new HashSet<>(protectedIds);
        List<Integer> byRecency = new ArrayList<>();

        for (int id : sectionIds) {
            if (!protectedIds.contains(id)) { // pinned ones (Search, Settings) never take one of the recent slots
                byRecency.add(id);
            }
        }

        Collections.sort(byRecency, new Comparator<Integer>() {
            @Override
            public int compare(Integer a, Integer b) {
                return Long.compare(mUsage.get(b).lastActivityMs(), mUsage.get(a).lastActivityMs());
            }
        });

        for (int i = 0; i < byRecency.size() && i < MIN_RECENT_VISIBLE; i++) {
            kept.add(byRecency.get(i));
        }

        long limitMs = hideAfterDays * DAY_MS;

        for (int id : sectionIds) {
            if (!kept.contains(id) && nowMs - mUsage.get(id).lastActivityMs() > limitMs) {
                hidden.add(id);
            }
        }

        return hidden;
    }

    /**
     * The sidebar's entries in order: the visible sections, then the More item, or Less while expanded, when something is hidden.
     * Collapsed the hidden sections are left out, expanded they show in their normal order.
     */
    public static List<Integer> entries(List<Integer> sectionIds, Set<Integer> hidden, boolean expanded) {
        List<Integer> result = new ArrayList<>();

        for (int id : sectionIds) {
            if (expanded || !hidden.contains(id)) {
                result.add(id);
            }
        }

        if (!hidden.isEmpty()) {
            result.add(expanded ? LESS_ID : MORE_ID);
        }

        return result;
    }

    public static boolean isExpansionItem(int sectionId) {
        return sectionId == MORE_ID || sectionId == LESS_ID;
    }

    public static boolean isChoice(int days) {
        for (int choice : HIDE_AFTER_DAYS_CHOICES) {
            if (choice == days) {
                return true;
            }
        }

        return false;
    }

    /**
     * Saved as lines of {@code id,firstSeen,lastUsed,count}: a broken line is skipped
     */
    public String serialize() {
        StringBuilder sb = new StringBuilder();

        for (Map.Entry<Integer, Usage> entry : mUsage.entrySet()) {
            Usage usage = entry.getValue();
            sb.append(entry.getKey()).append(',').append(usage.firstSeenMs).append(',')
                    .append(usage.lastUsedMs).append(',').append(usage.count).append('\n');
        }

        return sb.toString();
    }

    public static UtubotSidebarUsage parse(@Nullable String data) {
        UtubotSidebarUsage usage = new UtubotSidebarUsage();

        if (data == null || data.isEmpty()) {
            return usage;
        }

        for (String line : data.split("\n")) {
            String[] parts = line.split(",");

            if (parts.length != 4) {
                continue;
            }

            try {
                usage.mUsage.put(Integer.parseInt(parts[0]),
                        new Usage(Long.parseLong(parts[1]), Long.parseLong(parts[2]), Integer.parseInt(parts[3])));
            } catch (NumberFormatException e) {
                // a broken line is dropped, the others stay
            }
        }

        return usage;
    }
}
