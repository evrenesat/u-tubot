package com.liskovsoft.smartyoutubetv2.common.app.models.search;

import android.text.TextUtils;

import com.liskovsoft.mediaserviceinterfaces.ContentService;
import com.liskovsoft.mediaserviceinterfaces.ServiceManager;
import com.liskovsoft.sharedutils.mylogger.Log;
import com.liskovsoft.smartyoutubetv2.common.app.models.search.vineyard.Tag;
import com.liskovsoft.sharedutils.rx.RxHelper;
import com.liskovsoft.youtubeapi.service.YouTubeServiceManager;
import io.reactivex.disposables.Disposable;

import java.util.function.BooleanSupplier;

public class MediaServiceSearchTagProvider implements SearchTagsProvider {
    private static final String TAG = MediaServiceSearchTagProvider.class.getSimpleName();
    private final ContentService mContentService;
    private final boolean mIgnoreEmptyQuery;
    private final BooleanSupplier mNoSuggestions;
    private Disposable mTagsAction;

    public MediaServiceSearchTagProvider(boolean ignoreEmptyQuery) {
        this(ignoreEmptyQuery, () -> false);
    }

    /** @param noSuggestions true while the screen searches films: YouTube's suggestions are not asked for then */
    public MediaServiceSearchTagProvider(boolean ignoreEmptyQuery, BooleanSupplier noSuggestions) {
        mNoSuggestions = noSuggestions;
        mIgnoreEmptyQuery = ignoreEmptyQuery;
        ServiceManager service = YouTubeServiceManager.instance();
        mContentService = service.getContentService();
    }

    @Override
    public void search(String query, ResultsCallback callback) {
        RxHelper.disposeActions(mTagsAction);

        if (mNoSuggestions.getAsBoolean() || mIgnoreEmptyQuery && TextUtils.isEmpty(query)) {
            callback.onResults(null);
            return;
        }

        mTagsAction = mContentService.getSearchTagsObserve(query)
                .subscribe(
                        tags -> callback.onResults(Tag.from(tags)),
                        error -> Log.e(TAG, "Result is empty. Just ignore it. Error msg: %s", error.getMessage())
                );
    }
}
