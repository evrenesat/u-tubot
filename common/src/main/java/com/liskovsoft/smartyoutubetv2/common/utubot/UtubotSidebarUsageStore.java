package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;
import android.content.SharedPreferences;

import androidx.annotation.Nullable;

import java.util.List;
import java.util.Set;

/**
 * The on-device usage of the sidebar's sections, in SharedPreferences {@code utubot_sidebar_usage} (UTB-859). Per device on purpose:
 * it is not synced. Reads and writes go through {@link UtubotSidebarUsage}, which holds the rules.
 */
public final class UtubotSidebarUsageStore {
    static final String PREFS = "utubot_sidebar_usage";
    private static final String KEY_DATA = "usage";
    private static UtubotSidebarUsageStore sInstance;

    private final Context mContext;
    private UtubotSidebarUsage mUsage;

    private UtubotSidebarUsageStore(Context context) {
        mContext = context.getApplicationContext();
        mUsage = UtubotSidebarUsage.parse(prefs().getString(KEY_DATA, null));
    }

    static synchronized void resetInstanceForTesting() {
        sInstance = null;
    }

    public static synchronized UtubotSidebarUsageStore instance(Context context) {
        if (sInstance == null) {
            sInstance = new UtubotSidebarUsageStore(context);
        }

        return sInstance;
    }

    /**
     * The sections in the sidebar now (see BrowsePresenter): the ones hidden by use for the given days
     */
    public Set<Integer> hiddenIds(List<Integer> sectionIds, Set<Integer> protectedIds, int hideAfterDays, long nowMs) {
        Set<Integer> hidden = mUsage.hiddenIds(sectionIds, protectedIds, hideAfterDays, nowMs);
        save();
        return hidden;
    }

    public void recordUse(int sectionId, long nowMs) {
        mUsage.recordUse(sectionId, nowMs);
        save();
    }

    @Nullable
    public UtubotSidebarUsage.Usage getUsage(int sectionId) {
        return mUsage.getUsage(sectionId);
    }

    /**
     * The "Show all items again (reset usage)" action: every section counts as new from its next sight
     */
    public void reset() {
        mUsage = new UtubotSidebarUsage();
        save();
    }

    private void save() {
        prefs().edit().putString(KEY_DATA, mUsage.serialize()).commit();
    }

    private SharedPreferences prefs() {
        return mContext.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }
}
