package com.liskovsoft.smartyoutubetv2.tv.ui.browse.video;

import android.os.Bundle;

import androidx.annotation.Nullable;
import androidx.leanback.widget.FocusHighlight;
import androidx.leanback.widget.VerticalGridPresenter;

import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.VideoGroup;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.BrowsePresenter;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.interfaces.VideoGroupPresenter;
import com.liskovsoft.smartyoutubetv2.tv.adapter.VideoGroupObjectAdapter;
import com.liskovsoft.smartyoutubetv2.tv.presenter.InboxRowPresenter;
import com.liskovsoft.smartyoutubetv2.tv.ui.browse.interfaces.VideoSection;
import com.liskovsoft.smartyoutubetv2.tv.ui.common.LeanbackActivity;
import com.liskovsoft.smartyoutubetv2.tv.ui.common.UriBackgroundManager;
import com.liskovsoft.smartyoutubetv2.tv.ui.mod.fragments.GridFragment;

import java.util.ArrayList;
import java.util.List;

/**
 * The classic skin's dense Inbox list (UTB-3550): one vertical row per video, the same dense row as the modern skin, not a wall
 * of thumbnail cards. The backend-only Inbox group never asks YouTube for continuation.
 */
public class VideoListFragment extends GridFragment implements VideoSection {
    private static final String TAG = VideoListFragment.class.getSimpleName();
    private VideoGroupObjectAdapter mListAdapter;
    private final List<VideoGroup> mPendingUpdates = new ArrayList<>();
    private VideoGroupPresenter mMainPresenter;
    private InboxRowPresenter mRowPresenter;
    private UriBackgroundManager mBackgroundManager;
    private int mPendingPosition = -1;
    private Video mPendingItem;

    @Override
    public void onCreate(@Nullable Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);

        if (getActivity() == null) {
            throw new IllegalStateException("VideoListFragment doesn't attached to the activity");
        }

        mMainPresenter = BrowsePresenter.instance(getContext());
        mRowPresenter = new InboxRowPresenter(mMainPresenter);
        mBackgroundManager = ((LeanbackActivity) getActivity()).getBackgroundManager();

        setupAdapter();
        setupEventListeners();
        applyPendingUpdates();

        if (getMainFragmentAdapter().getFragmentHost() != null) {
            getMainFragmentAdapter().getFragmentHost().notifyDataReady(getMainFragmentAdapter());
        }
    }

    private void applyPendingUpdates() {
        List<VideoGroup> copyArray = new ArrayList<>(mPendingUpdates);
        mPendingUpdates.clear();

        for (VideoGroup group : copyArray) {
            update(group);
        }
    }

    private void setupAdapter() {
        VerticalGridPresenter presenter = new VerticalGridPresenter(FocusHighlight.ZOOM_FACTOR_NONE, false);
        presenter.setNumberOfColumns(1);
        setGridPresenter(presenter);

        if (mListAdapter == null) {
            mListAdapter = new VideoGroupObjectAdapter(mRowPresenter);
            mRowPresenter.setAdapter(mListAdapter);
            setAdapter(mListAdapter);
        }
    }

    private void setupEventListeners() {
        setOnItemViewClickedListener((itemViewHolder, item, rowViewHolder, row) -> {
            if (item instanceof Video) {
                mMainPresenter.onVideoItemClicked((Video) item);
            }
        });
        setOnItemViewSelectedListener((itemViewHolder, item, rowViewHolder, row) -> {
            if (item instanceof Video) {
                mBackgroundManager.setBackgroundFrom((Video) item);
                mMainPresenter.onVideoItemSelected((Video) item);
            }
        });
    }

    @Override
    public void update(VideoGroup group) {
        if (mListAdapter == null) {
            mPendingUpdates.add(group);
            return;
        }

        int action = group.getAction();

        if ((action == VideoGroup.ACTION_SYNC || action == VideoGroup.ACTION_REPLACE)
                && getBrowseGrid() != null && getBrowseGrid().isComputingLayout()) {
            return;
        }

        if (action == VideoGroup.ACTION_REPLACE) {
            clear();
        } else if (action == VideoGroup.ACTION_REMOVE) {
            mListAdapter.remove(group);
            return;
        } else if (action == VideoGroup.ACTION_REMOVE_AUTHOR) {
            mListAdapter.removeAuthor(group);
            return;
        } else if (action == VideoGroup.ACTION_SYNC) {
            mListAdapter.sync(group);
            return;
        }

        if (group.isEmpty()) {
            return;
        }

        mListAdapter.add(group);
        restorePosition();
    }

    @Override
    public void clear() {
        if (mListAdapter != null) {
            mListAdapter.clear();
        }
    }

    @Override
    public boolean isEmpty() {
        if (mListAdapter == null) {
            return mPendingUpdates.isEmpty();
        }

        return mListAdapter.size() == 0;
    }

    @Override
    public int getPosition() {
        return getSelectedPosition();
    }

    @Override
    public void setPosition(int index) {
        if (index < 0) {
            return;
        }

        mPendingPosition = index;
        mPendingItem = null;
        restorePosition();
    }

    @Override
    public void selectItem(Video item) {
        if (item == null) {
            return;
        }

        mPendingItem = item;
        mPendingPosition = -1;
        restorePosition();
    }

    private void restorePosition() {
        if (mListAdapter == null) {
            return;
        }

        if (mPendingItem != null) {
            int index = mListAdapter.indexOfAlt(mPendingItem);
            if (index >= 0) {
                setSelectedPosition(index);
                mPendingItem = null;
                mPendingPosition = -1;
            }
            return;
        }

        if (mPendingPosition != -1 && mPendingPosition < mListAdapter.size()) {
            setSelectedPosition(mPendingPosition);
            mPendingPosition = -1;
        }
    }
}
