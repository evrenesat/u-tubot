package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;

import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;

import java.util.Arrays;
import java.util.Collections;
import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotSidebarUsageStoreTest {
    private static final long T0 = 1_000_000_000L;
    private static final long DAY = UtubotSidebarUsage.DAY_MS;
    private static final List<Integer> IDS = Arrays.asList(1, 2, 3, 4, 5, 11);

    @Before
    public void setUp() {
        UtubotSidebarUsageStore.resetInstanceForTesting();
        clearPrefs();
    }

    private static Context context() {
        return RuntimeEnvironment.getApplication();
    }

    private static void clearPrefs() {
        context().getSharedPreferences(UtubotSidebarUsageStore.PREFS, Context.MODE_PRIVATE).edit().clear().commit();
        UtubotSidebarUsageStore.instance(context()).reset();
    }

    @Test
    public void useIsPersistedAcrossReads() {
        UtubotSidebarUsageStore.instance(context()).recordUse(4, T0);
        UtubotSidebarUsage.Usage usage = UtubotSidebarUsageStore.instance(context()).getUsage(4);

        assertEquals(T0, usage.lastUsedMs);
        assertEquals(1, usage.count);
        assertTrue(context().getSharedPreferences(UtubotSidebarUsageStore.PREFS, Context.MODE_PRIVATE)
                .getString("usage", "").contains("4,"));
    }

    @Test
    public void hiddenIdsUseTheStoredUseAndAgeTheSections() {
        UtubotSidebarUsageStore store = UtubotSidebarUsageStore.instance(context());
        store.hiddenIds(IDS, Collections.emptySet(), 14, T0);
        for (int id : IDS) {
            store.recordUse(id, T0);
        }

        assertFalse(store.hiddenIds(IDS, Collections.emptySet(), 14, T0 + 13 * DAY).contains(4));
        assertTrue(store.hiddenIds(IDS, Collections.emptySet(), 14, T0 + 15 * DAY).contains(4));
    }

    @Test
    public void resetForgetsTheUsageAndTheSectionsCountAgainFromTheirNextSight() {
        UtubotSidebarUsageStore store = UtubotSidebarUsageStore.instance(context());
        store.recordUse(4, T0);

        store.reset();

        assertNull(store.getUsage(4));
        assertTrue(store.hiddenIds(IDS, Collections.emptySet(), 14, T0 + 100 * DAY).isEmpty());
    }

    @Test
    public void aBrokenSavedValueStartsEmpty() {
        context().getSharedPreferences(UtubotSidebarUsageStore.PREFS, Context.MODE_PRIVATE).edit().putString("usage", "x,y").commit();

        assertTrue(UtubotSidebarUsage.parse(context().getSharedPreferences(UtubotSidebarUsageStore.PREFS, Context.MODE_PRIVATE)
                .getString("usage", null)).isEmpty());
    }
}
