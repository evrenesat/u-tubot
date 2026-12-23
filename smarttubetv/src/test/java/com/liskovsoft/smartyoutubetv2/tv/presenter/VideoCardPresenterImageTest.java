package com.liskovsoft.smartyoutubetv2.tv.presenter;

import android.app.Application;
import android.content.Context;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.graphics.drawable.ColorDrawable;
import android.graphics.drawable.Drawable;
import android.view.ContextThemeWrapper;
import android.widget.FrameLayout;

import androidx.leanback.widget.Presenter;

import com.bumptech.glide.load.DataSource;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmsBrowse;
import com.liskovsoft.smartyoutubetv2.tv.R;
import com.liskovsoft.smartyoutubetv2.tv.ui.widgets.complexcardview.ComplexImageCardView;

import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.Shadows;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.ConscryptMode;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

/**
 * What the classic card does with the picture of a card it is bound to (UTB-1261): a view recycled for another title shows no
 * poster of the one before, a card bound again in place keeps the poster it shows, and a Glide callback that arrives after the view
 * moved to another card is dropped instead of being put on it.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28, application = Application.class)
@ConscryptMode(ConscryptMode.Mode.OFF)
public class VideoCardPresenterImageTest {
    /** The tag of the Summary control of a card on a touch screen (VideoCardPresenter.UTUBOT_SUMMARY_TAG) */
    private static final String SUMMARY_TAG = "utubot_card_summary_control";

    private VideoCardPresenter mPresenter;
    private Presenter.ViewHolder mHolder;
    private ComplexImageCardView mCard;

    @Before
    public void setUp() {
        Context context = new ContextThemeWrapper(RuntimeEnvironment.getApplication(), R.style.App_Theme_Leanback_Browse);

        mPresenter = new VideoCardPresenter();
        mHolder = mPresenter.onCreateViewHolder(new FrameLayout(context));
        mCard = (ComplexImageCardView) mHolder.view;
    }

    private void bind(Video video) {
        mPresenter.onBindViewHolder(mHolder, video);
    }

    private Drawable shown() {
        return mCard.getMainImageView().getDrawable();
    }

    private static Video film(String id, String poster) {
        return UtubotFilmsBrowse.card("movie", id, "Film " + id, poster, "Film", 0f);
    }

    private static Video video(String id) {
        Video video = new Video();
        video.videoId = id;
        video.title = "Video " + id;
        video.cardImageUrl = "http://p/" + id + ".jpg";

        return video;
    }

    @Test
    public void aCardRecycledForAnotherFilmShowsNoPosterOfTheFirst() {
        bind(film("tt1", "http://p/one.jpg"));
        mCard.getMainImageView().setImageDrawable(new ColorDrawable(Color.RED)); // One's poster is in

        bind(film("tt2", "http://p/two.jpg"));

        assertNull("the card of Two shows no poster of One", shown());
    }

    @Test
    public void aCardRecycledForAVideoShowsNoPosterOfTheFilm() {
        bind(film("tt1", "http://p/one.jpg"));
        mCard.getMainImageView().setImageDrawable(new ColorDrawable(Color.RED));

        bind(video("vid1"));

        assertNull("the card of the video shows no poster of the film", shown());
    }

    @Test
    public void aCardBoundAgainInPlaceKeepsThePosterItShows() {
        bind(film("tt1", "http://p/one.jpg"));
        mCard.getMainImageView().setImageDrawable(new ColorDrawable(Color.RED));

        bind(UtubotFilmsBrowse.card("movie", "tt1", "Film tt1", "http://p/dearrow.jpg", "Film", 0f)); // the same film, a new picture

        Drawable kept = shown();
        assertNotNull("a card bound again in place keeps the poster it shows", kept);
        assertEquals("and it is the one it showed", Color.RED, ((ColorDrawable) kept).getColor());
    }

    @Test
    public void aCallbackOfTheFilmTheCardWasRecycledFromIsNotApplied() {
        Video one = film("tt1", "http://p/one.jpg");
        bind(one);
        mCard.getMainImageView().setImageDrawable(new ColorDrawable(Color.RED));
        bind(film("tt2", "http://p/two.jpg"));

        VideoCardPresenter.ImageListener late = mPresenter.new ImageListener(mCard, CardImageState.keyOf(one),
                "http://p/one.jpg", false, true);

        assertTrue("the picture of a card the view is bound to no more is not applied to it",
                late.onResourceReady(new ColorDrawable(Color.GREEN), "http://p/one.jpg", null, DataSource.MEMORY_CACHE, false));
        assertNull(shown());
        assertTrue("nor is the picture its failure would put there", late.onLoadFailed(null, "http://p/one.jpg", null, false));
    }

    @Test
    public void aCallbackOfTheCardTheViewShowsIsApplied() {
        Video two = film("tt2", "http://p/two.jpg");
        bind(two);

        VideoCardPresenter.ImageListener current = mPresenter.new ImageListener(mCard, CardImageState.keyOf(two),
                "http://p/two.jpg", false, true);

        assertFalse("the picture of the card the view shows is applied",
                current.onResourceReady(new ColorDrawable(Color.GREEN), "http://p/two.jpg", null, DataSource.MEMORY_CACHE, false));
    }

    @Test
    public void aFilmReboundOverAVideoCardHasNoSummaryControl() {
        Shadows.shadowOf(RuntimeEnvironment.getApplication().getPackageManager())
                .setSystemFeature(PackageManager.FEATURE_TOUCHSCREEN, true);

        bind(video("vid1"));
        assertNotNull("a video card of a touch screen carries the Summary control", mCard.findViewWithTag(SUMMARY_TAG));

        bind(film("tt1", "http://p/one.jpg"));

        assertNull("a film poster keeps no Summary control of the video it replaced", mCard.findViewWithTag(SUMMARY_TAG));
    }
}