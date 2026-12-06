package com.liskovsoft.smartyoutubetv2.tv.ui.modern.widgets;

import android.app.Activity;
import android.view.View;

import com.liskovsoft.smartyoutubetv2.common.app.models.data.BrowseSection;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotSidebarUsage;
import com.liskovsoft.smartyoutubetv2.tv.ui.modern.browse.RailModel;

import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.ConscryptMode;

import java.util.ArrayList;
import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

/**
 * The More item in the modern rail (UTB-859): a rebuild keeps the focus on More or Less, and focus on More never reports a section.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 33, application = android.app.Application.class)
@ConscryptMode(ConscryptMode.Mode.OFF)
public class ModernNavRailMoreTest {
    private static final int HOME = 1;
    private static final int SHORTS = 2;

    private ModernNavRail mRail;
    private final List<Integer> mFocused = new ArrayList<>();
    private final List<Integer> mClicked = new ArrayList<>();
    private int mLeft;
    private int mNonSection;

    @Before
    public void setUp() {
        Activity activity = Robolectric.buildActivity(Activity.class).setup().get();
        mRail = new ModernNavRail(activity);
        mRail.setListener(new ModernNavRail.Listener() {
            @Override
            public void onSectionFocused(int sectionId) {
                mFocused.add(sectionId);
            }

            @Override
            public void onSectionClicked(int sectionId) {
                mClicked.add(sectionId);
            }

            @Override
            public void onSectionLongPressed(int sectionId) {
            }

            @Override
            public void onAccountClicked() {
            }

            @Override
            public void onAccountLongClicked() {
            }

            @Override
            public void onExpandChanged(float fraction) {
            }

            @Override
            public void onFocusLeft() {
                mLeft++;
            }

            @Override
            public void onFocusOnNonSection() {
                mNonSection++;
            }
        });
        activity.setContentView(mRail);
    }

    private static RailModel model(int... ids) {
        RailModel model = new RailModel();
        for (int id : ids) {
            model.add(-1, new BrowseSection(id, "s" + id, BrowseSection.TYPE_ROW, 0));
        }
        return model;
    }

    /** The reviewer's probe: the focused More survives a rebuild with the same entries, and no section is reported for it */
    @Test
    public void focusStaysOnMoreAcrossARebuild() {
        mRail.setModel(model(HOME, SHORTS, UtubotSidebarUsage.MORE_ID));
        View more = findRow(UtubotSidebarUsage.MORE_ID);
        mRail.setDescendantFocusability(android.view.ViewGroup.FOCUS_AFTER_DESCENDANTS);
        assertTrue(more.requestFocus());

        mRail.setModel(model(HOME, SHORTS, UtubotSidebarUsage.MORE_ID));

        assertEquals(UtubotSidebarUsage.MORE_ID, focusedSectionId());
        assertFalse(mFocused.contains(UtubotSidebarUsage.MORE_ID));
    }

    /** Leaving the rail while it rebuilds is not the viewer leaving it: Listener.onFocusLeft is not sent for the rebuild */
    @Test
    public void aRebuildDoesNotReportTheRailAsLeft() {
        List<Boolean> left = new ArrayList<>();
        mRail.setListener(new ModernNavRail.Listener() {
            @Override public void onSectionFocused(int sectionId) { }
            @Override public void onSectionClicked(int sectionId) { }
            @Override public void onSectionLongPressed(int sectionId) { }
            @Override public void onAccountClicked() { }
            @Override public void onAccountLongClicked() { }
            @Override public void onExpandChanged(float fraction) { }
            @Override public void onFocusLeft() { left.add(true); }
            @Override public void onFocusOnNonSection() { }
        });
        mRail.setModel(model(HOME, UtubotSidebarUsage.MORE_ID));
        findRow(UtubotSidebarUsage.MORE_ID).requestFocus();

        mRail.setModel(model(HOME, UtubotSidebarUsage.LESS_ID));

        assertTrue(left.isEmpty());
    }

    /** Focus resting on More, as the viewer lands on it, is not a section: the rail reports nothing for it */
    @Test
    public void restingFocusOnMoreIsNotReportedAsASection() {
        mRail.setModel(model(HOME, SHORTS, UtubotSidebarUsage.MORE_ID));
        mRail.setDescendantFocusability(android.view.ViewGroup.FOCUS_AFTER_DESCENDANTS);

        assertTrue(findRow(UtubotSidebarUsage.MORE_ID).requestFocus());
        org.robolectric.shadows.ShadowLooper.idleMainLooper(1000, java.util.concurrent.TimeUnit.MILLISECONDS);

        assertFalse(mFocused.contains(UtubotSidebarUsage.MORE_ID));
        assertTrue(mFocused.isEmpty());
    }

    /** The viewer's OK on More: the rail swaps More for Less in one update and the focus stays on the expansion item */
    @Test
    public void theFocusFollowsMoreToLessInOneUpdate() {
        mRail.setModel(model(HOME, SHORTS, UtubotSidebarUsage.MORE_ID));
        mRail.setDescendantFocusability(android.view.ViewGroup.FOCUS_AFTER_DESCENDANTS);
        assertTrue(findRow(UtubotSidebarUsage.MORE_ID).requestFocus());

        mRail.setModel(model(HOME, SHORTS, UtubotSidebarUsage.LESS_ID));

        assertEquals(UtubotSidebarUsage.LESS_ID, focusedSectionId());
    }

    /** Leaving the rail reports it once: the fragment collapses the hidden sections on it */
    @Test
    public void leavingTheRailReportsFocusLeft() {
        mRail.setModel(model(HOME, SHORTS, UtubotSidebarUsage.MORE_ID));
        mRail.setDescendantFocusability(android.view.ViewGroup.FOCUS_AFTER_DESCENDANTS);
        assertTrue(findRow(HOME).requestFocus());
        assertEquals(0, mLeft);

        View outside = new View(mRail.getContext());
        outside.setFocusable(true);
        ((android.view.ViewGroup) mRail.getParent()).addView(outside);
        assertTrue(outside.requestFocus());

        assertEquals(1, mLeft);
    }

    /** The account item, More and Less are not sections: focus on them reports the non-section, and never a section */
    @Test
    public void focusOnMoreReportsANonSection() {
        mRail.setModel(model(HOME, SHORTS, UtubotSidebarUsage.MORE_ID));
        mRail.setDescendantFocusability(android.view.ViewGroup.FOCUS_AFTER_DESCENDANTS);

        assertTrue(findRow(UtubotSidebarUsage.MORE_ID).requestFocus());

        assertEquals(1, mNonSection);
        assertTrue(mFocused.isEmpty());
    }

    /** Focus on a section is not a non-section: the rail reports the section and no non-section */
    @Test
    public void focusOnASectionIsNotANonSection() {
        mRail.setModel(model(HOME, SHORTS, UtubotSidebarUsage.MORE_ID));
        mRail.setDescendantFocusability(android.view.ViewGroup.FOCUS_AFTER_DESCENDANTS);

        assertTrue(findRow(SHORTS).requestFocus());

        assertEquals(0, mNonSection);
    }

    /** The section id of the focused row, or -1 when the focus is not on a section (the rail's own rows are tagged with Entry) */
    private int focusedSectionId() {
        View focused = mRail.findFocus();
        for (View item : items()) {
            if (item == focused || item.isFocused()) {
                return entryId(item);
            }
        }
        return -1;
    }

    @SuppressWarnings("unchecked")
    private List<View> items() {
        try {
            java.lang.reflect.Field items = ModernNavRail.class.getDeclaredField("mItems");
            items.setAccessible(true);
            return (List<View>) items.get(mRail);
        } catch (ReflectiveOperationException e) {
            throw new AssertionError(e);
        }
    }

    private int entryId(View item) {
        try {
            Object entry = item.getTag();
            java.lang.reflect.Field id = entry.getClass().getDeclaredField("id");
            id.setAccessible(true);
            return id.getInt(entry);
        } catch (ReflectiveOperationException e) {
            throw new AssertionError(e);
        }
    }

    /** The rail's item of a section, as the rail built it: each row is tagged with its Entry (type, id) */
    @SuppressWarnings("unchecked")
    private View findRow(int sectionId) {
        try {
            java.lang.reflect.Field items = ModernNavRail.class.getDeclaredField("mItems");
            items.setAccessible(true);
            for (View item : (List<View>) items.get(mRail)) {
                Object entry = item.getTag();
                java.lang.reflect.Field type = entry.getClass().getDeclaredField("type");
                java.lang.reflect.Field id = entry.getClass().getDeclaredField("id");
                type.setAccessible(true);
                id.setAccessible(true);
                if (type.getInt(entry) == 2 && id.getInt(entry) == sectionId) {
                    return item;
                }
            }
        } catch (ReflectiveOperationException e) {
            throw new AssertionError(e);
        }
        return null;
    }
}
