package com.liskovsoft.smartyoutubetv2.tv.ui.modern.browse;

import android.annotation.SuppressLint;
import android.content.Context;
import android.content.res.Resources;
import android.text.TextUtils;
import android.util.TypedValue;
import android.view.View;
import android.widget.FrameLayout;
import android.widget.TextView;

import androidx.annotation.Nullable;
import androidx.core.content.ContextCompat;
import androidx.leanback.widget.BaseGridView;
import androidx.leanback.widget.ItemBridgeAdapter;
import androidx.leanback.widget.OnChildViewHolderSelectedListener;
import androidx.leanback.widget.VerticalGridView;
import androidx.recyclerview.widget.RecyclerView;

import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.VideoGroup;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.interfaces.VideoGroupPresenter;
import com.liskovsoft.smartyoutubetv2.tv.R;
import com.liskovsoft.smartyoutubetv2.tv.adapter.VideoGroupObjectAdapter;
import com.liskovsoft.smartyoutubetv2.tv.presenter.InboxRowPresenter;

/**
 * The Inbox's dense list (UTB-3550): one vertical row per video, a small picture, title, channel, length, when, what is ready and
 * what is still being made with its progress. At least seven rows fit on a TV screen, and the summary-only rows sit below under
 * "Also looked at" in the quieter part.
 */
@SuppressLint("ViewConstructor") // created from code with its presenter, never inflated from a layout
public class ModernInboxListView extends FrameLayout implements ModernSection {
    private final VerticalGridView mList;
    private final VideoGroupObjectAdapter mAdapter;
    private final VideoGroupPresenter mPresenter;
    private int mPendingPosition = -1;
    private Video mPendingItem;

    public ModernInboxListView(Context context, VideoGroupPresenter presenter) {
        super(context);

        mPresenter = presenter;
        InboxRowPresenter rowPresenter = new InboxRowPresenter(mPresenter);
        mAdapter = new VideoGroupObjectAdapter(rowPresenter);
        rowPresenter.setAdapter(mAdapter);
        setClipChildren(true);

        Resources res = getResources();
        int contentLeft = res.getDimensionPixelSize(R.dimen.modern_content_left);
        int topMargin = res.getDimensionPixelSize(R.dimen.modern_tile_top_margin);

        mList = new VerticalGridView(context);
        mList.setClipChildren(false);
        mList.setClipToPadding(false);
        mList.setPadding(contentLeft, topMargin, contentLeft, topMargin);
        mList.setVerticalSpacing(res.getDimensionPixelSize(R.dimen.modern_inbox_row_gap));
        mList.setNumColumns(1);
        mList.setWindowAlignment(BaseGridView.WINDOW_ALIGN_NO_EDGE);
        mList.setWindowAlignmentOffset(topMargin);
        mList.setWindowAlignmentOffsetPercent(BaseGridView.WINDOW_ALIGN_OFFSET_PERCENT_DISABLED);
        mList.setItemAlignmentOffset(0);
        mList.setItemAlignmentOffsetPercent(0);

        ItemBridgeAdapter bridge = new ItemBridgeAdapter(mAdapter);
        bridge.setAdapterListener(new ItemBridgeAdapter.AdapterListener() {
            @Override
            public void onBind(ItemBridgeAdapter.ViewHolder viewHolder) {
                viewHolder.itemView.setOnClickListener(v -> mPresenter.onVideoItemClicked((Video) viewHolder.getItem()));
            }
        });
        mList.setAdapter(bridge);
        mList.setOnChildViewHolderSelectedListener(new OnChildViewHolderSelectedListener() {
            @Override
            public void onChildViewHolderSelected(RecyclerView parent, RecyclerView.ViewHolder child, int position, int subposition) {
                onItemSelected(position);
            }
        });

        addView(mList, new LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.MATCH_PARENT));
    }

    @Override
    public View getView() {
        return this;
    }

    /**
     * Explains the section above its rows (e.g. the Inbox message), as the modern grid does (see BrowseSection.getMessage)
     */
    public void setMessage(@Nullable String message) {
        if (TextUtils.isEmpty(message)) {
            return;
        }

        Resources res = getResources();
        int contentLeft = mList.getPaddingLeft();
        int topMargin = res.getDimensionPixelSize(R.dimen.modern_tile_top_margin);
        int width = res.getDisplayMetrics().widthPixels - contentLeft - res.getDimensionPixelSize(R.dimen.modern_grid_end_margin);

        TextView view = new TextView(getContext());
        view.setText(message);
        view.setTextColor(ContextCompat.getColor(getContext(), R.color.modern_text_secondary));
        view.setTextSize(TypedValue.COMPLEX_UNIT_PX, res.getDimension(R.dimen.modern_search_field_text));
        view.setMaxLines(2);
        view.setEllipsize(TextUtils.TruncateAt.END);
        view.measure(MeasureSpec.makeMeasureSpec(width, MeasureSpec.EXACTLY), MeasureSpec.makeMeasureSpec(0, MeasureSpec.UNSPECIFIED));

        LayoutParams params = new LayoutParams(width, LayoutParams.WRAP_CONTENT);
        params.leftMargin = contentLeft;
        params.topMargin = topMargin;
        addView(view, params);

        // The rows below it keep their top room and focus ring space
        int offset = topMargin + view.getMeasuredHeight();
        mList.setPadding(contentLeft, offset + topMargin, mList.getPaddingRight(), mList.getPaddingBottom());
        mList.setWindowAlignmentOffset(offset + topMargin);
    }

    @Override
    public void update(VideoGroup group) {
        int action = group.getAction();

        if (action == VideoGroup.ACTION_REPLACE) {
            clear();
        } else if (action == VideoGroup.ACTION_REMOVE) {
            mAdapter.remove(group);
            return;
        } else if (action == VideoGroup.ACTION_REMOVE_AUTHOR) {
            mAdapter.removeAuthor(group);
            return;
        } else if (action == VideoGroup.ACTION_SYNC) {
            mAdapter.sync(group);
            return;
        }

        if (group.isEmpty()) {
            return;
        }

        mAdapter.add(group);
        restorePosition();
    }

    @Override
    public void clear() {
        mAdapter.clear();
    }

    @Override
    public boolean isEmpty() {
        return mAdapter.size() == 0;
    }

    @Override
    public int getPosition() {
        return mList.getSelectedPosition();
    }

    @Override
    public void setPosition(int index) {
        mPendingPosition = index;
        mPendingItem = null;
        restorePosition();
    }

    @Override
    public void selectItem(Video item) {
        mPendingItem = item;
        mPendingPosition = -1;
        restorePosition();
    }

    @Override
    public boolean focusContent() {
        return mList.requestFocus();
    }

    private void restorePosition() {
        if (mPendingItem != null) {
            int index = mAdapter.indexOfAlt(mPendingItem);
            if (index >= 0) {
                mList.setSelectedPosition(index);
                mPendingItem = null;
                mPendingPosition = -1;
            }
            return;
        }

        if (mPendingPosition != -1 && mPendingPosition < mAdapter.size()) {
            mList.setSelectedPosition(mPendingPosition);
            mPendingPosition = -1;
        }
    }

    private void onItemSelected(int position) {
        if (position < 0 || position >= mAdapter.size() || !mList.hasFocus()) {
            return;
        }

        Video video = (Video) mAdapter.get(position);

        if (video != null) {
            mPresenter.onVideoItemSelected(video);
        }
    }

}
