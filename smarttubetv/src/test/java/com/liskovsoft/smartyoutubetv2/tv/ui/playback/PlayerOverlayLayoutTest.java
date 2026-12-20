package com.liskovsoft.smartyoutubetv2.tv.ui.playback;

import android.content.Context;
import android.content.res.Configuration;
import android.view.ContextThemeWrapper;
import android.view.Gravity;
import android.view.LayoutInflater;
import android.view.View;
import android.view.ViewGroup;
import android.widget.FrameLayout;
import android.widget.TextView;

import com.liskovsoft.smartyoutubetv2.tv.R;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.ConscryptMode;

import java.util.ArrayList;
import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertTrue;

/**
 * What the player overlay shows: the views of {@code lb_playback_fragment.xml} and where they sit. The corner clock
 * ({@code global_time}, top right, its own setting) and the new player clock ({@code player_clock}, bottom left, only while the
 * controls are up) are separate views in separate corners; both start hidden and are shown at run time.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 33)
@ConscryptMode(ConscryptMode.Mode.OFF)
public class PlayerOverlayLayoutTest {

    @Test
    public void theOverlayKeepsEveryViewItShows() {
        View root = overlay(themed(RuntimeEnvironment.getApplication()));
        List<String> missing = new ArrayList<>();

        for (int id : new int[]{R.id.playback_fragment_root, R.id.surface_root, R.id.leanback_subtitles,
                R.id.live_chat_wrapper, R.id.live_chat, R.id.player_overlay_wrapper, R.id.global_time,
                R.id.global_ending_time, R.id.player_clock, R.id.debug_view_group, R.id.start_graph_view,
                R.id.youtube_overlay_stub, R.id.playback_fragment_background, R.id.playback_controls_dock}) {
            if (root.findViewById(id) == null) {
                missing.add(Integer.toHexString(id));
            }
        }

        assertTrue("the overlay lost views: " + missing, missing.isEmpty());
    }

    @Test
    public void theRootIsAFrameLayoutSoCornerGravityPlacesTheClock() {
        View root = overlay(themed(RuntimeEnvironment.getApplication()));

        assertTrue(root instanceof FrameLayout);
        assertEquals(root.getId(), R.id.playback_fragment_root);
    }

    @Test
    public void theClockIsDrawnLastSoTheScrimAndTheDockDoNotCoverIt() {
        ViewGroup root = (ViewGroup) overlay(themed(RuntimeEnvironment.getApplication()));

        assertEquals("the clock must be the last child of the root", R.id.player_clock, root.getChildAt(root.getChildCount() - 1).getId());
    }

    @Test
    public void thePlayerClockStartsHiddenInBottomLeftCornerWithAFixedMargin() {
        Context context = themed(RuntimeEnvironment.getApplication());
        View root = overlay(context);
        TextView clock = root.findViewById(R.id.player_clock);

        assertNotNull(clock);
        assertEquals(View.GONE, clock.getVisibility());

        FrameLayout.LayoutParams params = (FrameLayout.LayoutParams) clock.getLayoutParams();
        assertEquals(Gravity.BOTTOM | Gravity.LEFT, params.gravity);
        int density = (int) context.getResources().getDisplayMetrics().density;
        assertEquals(16 * density, params.bottomMargin);
        assertEquals(16 * density, params.leftMargin);
    }

    @Test
    public void theClockMarginDoesNotFollowTheFontScale() {
        Context base = RuntimeEnvironment.getApplication();
        Configuration configuration = new Configuration(base.getResources().getConfiguration());
        configuration.fontScale = 2f;
        Context context = themed(base.createConfigurationContext(configuration));
        TextView clock = overlay(context).findViewById(R.id.player_clock);

        FrameLayout.LayoutParams params = (FrameLayout.LayoutParams) clock.getLayoutParams();
        int density = (int) context.getResources().getDisplayMetrics().density;
        assertEquals(16 * density, params.bottomMargin);
    }

    @Test
    public void theCornerClockStaysInTheTopRightWrapper() {
        View root = overlay(themed(RuntimeEnvironment.getApplication()));
        View wrapper = root.findViewById(R.id.player_overlay_wrapper);

        assertNotNull(wrapper);
        assertEquals(Gravity.TOP | Gravity.RIGHT, ((FrameLayout.LayoutParams) wrapper.getLayoutParams()).gravity);
        assertNotNull(wrapper.findViewById(R.id.global_time));
        assertNotNull(wrapper.findViewById(R.id.global_ending_time));
        assertEquals(View.GONE, root.findViewById(R.id.global_time).getVisibility());
        assertEquals(View.GONE, root.findViewById(R.id.global_ending_time).getVisibility());
    }

    private static View overlay(Context context) {
        return LayoutInflater.from(context).inflate(R.layout.lb_playback_fragment, null);
    }

    private static Context themed(Context base) {
        return new ContextThemeWrapper(base, R.style.App_Theme_Leanback_Browse);
    }
}
