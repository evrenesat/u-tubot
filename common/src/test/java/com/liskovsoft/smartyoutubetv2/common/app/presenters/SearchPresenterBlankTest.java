package com.liskovsoft.smartyoutubetv2.common.app.presenters;

import static org.junit.Assert.assertTrue;

import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotYouTubeSearch;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;

import io.reactivex.Observable;
import io.reactivex.subjects.PublishSubject;

/** Temporary (UTB-1250): what the search screen shows before the fix when YouTube answers with no card. */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class SearchPresenterBlankTest {
    @Test
    public void aYouTubeAnswerWithNothingLeavesTheScreenBlank() {
        SearchPresenterGlobalTest.ShelfView view = Robolectric.buildActivity(SearchPresenterGlobalTest.ShelfView.class).setup().get();
        SearchPresenter presenter = SearchPresenter.instance(view);
        presenter.onFinish();
        presenter.onViewHidden();
        presenter.setView(view);

        PublishSubject<UtubotYouTubeSearch.Page> youTube = PublishSubject.create();
        presenter.setYouTubeSearchForTest(new UtubotYouTubeSearch.Source() {
            @Override
            public Observable<UtubotYouTubeSearch.Page> search(String text, int options) {
                return youTube;
            }

            @Override
            public Observable<UtubotYouTubeSearch.Page> next(Object next) {
                return Observable.empty();
            }
        });

        presenter.onSearch("dexter");
        youTube.onComplete();

        System.out.println("BLANK-CHECK titles=" + view.titles());
        assertTrue("the screen is left blank: " + view.titles(), view.titles().isEmpty());
    }
}