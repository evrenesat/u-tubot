package com.liskovsoft.smartyoutubetv2.tv.ui.modern.browse;

import android.annotation.SuppressLint;
import android.content.Context;
import android.content.res.Resources;
import android.view.LayoutInflater;
import android.view.View;
import android.view.ViewGroup;
import android.widget.FrameLayout;
import android.widget.TextView;

import androidx.annotation.NonNull;
import androidx.annotation.Nullable;
import androidx.core.content.ContextCompat;
import androidx.leanback.widget.BaseGridView;
import androidx.leanback.widget.HorizontalGridView;
import androidx.leanback.widget.ItemBridgeAdapter;
import androidx.leanback.widget.OnChildViewHolderSelectedListener;
import androidx.leanback.widget.PresenterSelector;
import androidx.leanback.widget.VerticalGridView;
import androidx.recyclerview.widget.RecyclerView;

import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.VideoGroup;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.interfaces.VideoGroupPresenter;
import com.liskovsoft.smartyoutubetv2.tv.R;
import com.liskovsoft.smartyoutubetv2.tv.util.RowContinuation;
import com.liskovsoft.smartyoutubetv2.tv.adapter.VideoGroupObjectAdapter;
import com.liskovsoft.smartyoutubetv2.tv.ui.modern.common.ModernStyle;
import com.liskovsoft.smartyoutubetv2.tv.ui.modern.common.ModernText;
import com.liskovsoft.smartyoutubetv2.tv.ui.modern.common.ModernTiles;
import com.liskovsoft.smartyoutubetv2.tv.ui.modern.widgets.ModernVideoCard;

/**
 * Vertical list of shelves. The focused shelf is aligned to the top and shows bigger tiles,
 * the focused tile is aligned to the content start.
 */
@SuppressLint("ViewConstructor") // created from code with its presenter, never inflated from a layout
public class ModernRowsView extends FrameLayout implements ModernSection, ShelfListModel.Listener {
    private final VerticalGridView mShelvesView;
    // Cards are shared by all the shelves: a new shelf reuses cards instead of inflating them
    private final RecyclerView.RecycledViewPool mCardPool = new RecyclerView.RecycledViewPool();
    private final ShelfListModel mModel;
    private final ShelvesAdapter mAdapter = new ShelvesAdapter();
    private final VideoGroupPresenter mPresenter;
    private final RowContinuation mContinuation = new RowContinuation();
    private int mContentLeft;
    // The hybrid skin: the classic rows (see ModernStyle)
    private final boolean mHybrid = ModernStyle.isHybrid();
    // The hybrid skin keeps the focused shelf the size of the others (as the classic rows): the tiles never grow under the focus
    private boolean mEnlargeFocusedShelf = !mHybrid;
    private final int mTileGap;
    private final int mFocusedWidth;
    private final int mFocusedThumbHeight;
    private final int mWidth;
    private final int mThumbHeight;
    private final int mTextArea;
    private final int mTileTopMargin;
    private final int mRingRoom;
    private final int mChannelSize;
    private int mShortsWidth;
    private int mShortsHeight;
    // The size of the cards that are no poster: the row size, or one compact size set by the page (see setCompactTiles)
    private int mTileWidth;
    private int mTileThumbHeight;
    private final int mHeaderFocusedColor;
    private final int mHeaderColor;
    private int mFocusedShelf = 0;
    private int mPendingPosition = -1;

    public ModernRowsView(Context context, VideoGroupPresenter presenter, PresenterSelector cardPresenter) {
        super(context);

        mPresenter = presenter;
        mModel = new ShelfListModel(cardPresenter, this);
        // Shelves scrolled above the content top never show under the top bar
        setClipChildren(true);

        Resources res = getResources();
        mContentLeft = res.getDimensionPixelSize(R.dimen.modern_content_left);
        mTileGap = res.getDimensionPixelSize(R.dimen.modern_tile_gap);
        mFocusedWidth = ModernTiles.size(context, R.dimen.modern_tile_width_focused_row);
        mFocusedThumbHeight = ModernTiles.size(context, R.dimen.modern_tile_thumb_height_focused_row);
        mWidth = ModernTiles.size(context, R.dimen.modern_tile_width_row);
        mThumbHeight = ModernTiles.size(context, R.dimen.modern_tile_thumb_height_row);
        mTileWidth = mWidth;
        mTileThumbHeight = mThumbHeight;
        mTextArea = res.getDimensionPixelSize(mHybrid ? R.dimen.modern_tile_text_area_hybrid : R.dimen.modern_tile_text_area);
        mTileTopMargin = res.getDimensionPixelSize(R.dimen.modern_tile_top_margin);
        // The hybrid skin: the focus ring goes around the text area at the bottom of a card
        mRingRoom = mHybrid ? (int) Math.ceil(res.getDimension(R.dimen.modern_focus_ring_inset)) : 0;
        mChannelSize = ModernTiles.size(context, R.dimen.modern_channel_tile_size);
        mShortsWidth = ModernTiles.shortsWidth(context);
        mShortsHeight = ModernTiles.shortsHeight(context);
        mHeaderFocusedColor = ContextCompat.getColor(context, R.color.modern_text_primary);
        mHeaderColor = ContextCompat.getColor(context, R.color.modern_text_header_unfocused);

        mCardPool.setMaxRecycledViews(0, 30);
        mShelvesView = new VerticalGridView(context);
        mShelvesView.setClipChildren(false);
        mShelvesView.setVerticalSpacing(res.getDimensionPixelSize(R.dimen.modern_shelf_spacing));
        mShelvesView.setWindowAlignment(BaseGridView.WINDOW_ALIGN_NO_EDGE);
        mShelvesView.setWindowAlignmentOffset(0);
        mShelvesView.setWindowAlignmentOffsetPercent(BaseGridView.WINDOW_ALIGN_OFFSET_PERCENT_DISABLED);
        mShelvesView.setItemAlignmentOffset(0);
        mShelvesView.setItemAlignmentOffsetPercent(0);
        mShelvesView.setAdapter(mAdapter);
        mShelvesView.setOnChildViewHolderSelectedListener(new OnChildViewHolderSelectedListener() {
            @Override
            public void onChildViewHolderSelected(RecyclerView parent, RecyclerView.ViewHolder child, int position, int subposition) {
                setFocusedShelf(position);
            }
        });

        addView(mShelvesView, new LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.MATCH_PARENT));
    }

    @Override
    public View getView() {
        return this;
    }

    /**
     * Start of shelf titles and tiles. Call before the first update.
     */
    public void setContentLeft(int contentLeft) {
        mContentLeft = contentLeft;
    }

    /**
     * One compact card size for every row that is no poster (the one search: more kinds on one screen), the same focused or not.
     * Posters keep their own size. Call before the first update.
     */
    public void setCompactTiles(int width, int thumbHeight) {
        mEnlargeFocusedShelf = false;
        mTileWidth = width;
        mTileThumbHeight = thumbHeight;
        mShortsWidth = width * 3 / 5;
        mShortsHeight = mShortsWidth * 16 / 9;
    }

    /**
     * Pages without the navigation rail keep the same tile size in every shelf.
     */
    public void setEnlargeFocusedShelf(boolean enlarge) {
        mEnlargeFocusedShelf = enlarge;
    }

    @Override
    public void update(VideoGroup group) {
        mModel.apply(group);

        if (mPendingPosition != -1 && mPendingPosition < mModel.size()) {
            setPosition(mPendingPosition);
        }
    }

    @Override
    public void clear() {
        mModel.clear();
        mFocusedShelf = 0;
    }

    @Override
    public boolean isEmpty() {
        return mModel.isEmpty();
    }

    @Override
    public int getPosition() {
        return mShelvesView.getSelectedPosition();
    }

    @Override
    public void setPosition(int index) {
        if (index < 0) {
            return;
        }

        if (index < mModel.size()) {
            mShelvesView.setSelectedPosition(index);
            mPendingPosition = -1;
        } else {
            mPendingPosition = index;
        }
    }

    /** The title of the shelf at the index, or null (a shelf is found again by its title when rows come and go around it) */
    @Nullable
    public String getShelfTitle(int index) {
        return index >= 0 && index < mModel.size() ? mModel.get(index).getTitle() : null;
    }

    /** The index of the shelf with this title, or -1 */
    public int indexOfShelf(String title) {
        for (int i = 0; i < mModel.size(); i++) {
            if (title.equals(mModel.get(i).getTitle())) {
                return i;
            }
        }

        return -1;
    }

    @Override
    public void selectItem(Video item) {
        // NOP: rows restore the shelf position only (same as classic rows)
    }

    @Override
    public boolean focusContent() {
        return mShelvesView.requestFocus();
    }

    @Override
    public void onShelfInserted(int position) {
        mAdapter.notifyItemInserted(position);
    }

    @Override
    public BaseGridView gridOfShelf(int position) {
        RecyclerView.ViewHolder holder = mShelvesView.findViewHolderForAdapterPosition(position);
        return holder instanceof ShelfViewHolder ? ((ShelfViewHolder) holder).mItems : null;
    }

    @Override
    public void onShelfRemoved(int position) {
        mAdapter.notifyItemRemoved(position);
    }

    @SuppressLint("NotifyDataSetChanged") // every shelf is gone
    @Override
    public void onShelvesCleared() {
        mAdapter.notifyDataSetChanged();
    }

    private void setFocusedShelf(int position) {
        if (position == mFocusedShelf) {
            return;
        }

        int previous = mFocusedShelf;
        mFocusedShelf = position;
        applyShelfState(previous);
        applyShelfState(position);
    }

    private void applyShelfState(int position) {
        RecyclerView.ViewHolder holder = mShelvesView.findViewHolderForAdapterPosition(position);

        if (holder instanceof ShelfViewHolder) {
            ((ShelfViewHolder) holder).applyFocusedState(position == mFocusedShelf);
        }
    }

    private void applyCardSize(View view, boolean focusedShelf, boolean shorts) {
        focusedShelf = focusedShelf && mEnlargeFocusedShelf;

        if (view instanceof ModernVideoCard) {
            ModernVideoCard card = (ModernVideoCard) view;
            // A poster keeps its size in the focused shelf: the row would jump
            focusedShelf = focusedShelf && !card.isFilmCard();
            int width = shorts ? mShortsWidth : focusedShelf ? mFocusedWidth : card.isFilmCard() ? mWidth : mTileWidth;
            int thumbHeight = shorts ? mShortsHeight : focusedShelf ? mFocusedThumbHeight : mTileThumbHeight;
            card.setThumbSize(width, thumbHeight);
            ViewGroup.LayoutParams params = card.getLayoutParams();
            if (params != null) {
                params.height = card.getThumbHeight() + mTextArea;
                card.setLayoutParams(params);
            }
        }
    }

    private final class ShelvesAdapter extends RecyclerView.Adapter<ShelfViewHolder> {
        @NonNull
        @Override
        public ShelfViewHolder onCreateViewHolder(@NonNull ViewGroup parent, int viewType) {
            View view = LayoutInflater.from(parent.getContext()).inflate(R.layout.modern_shelf, parent, false);
            return new ShelfViewHolder(view);
        }

        @Override
        public void onBindViewHolder(@NonNull ShelfViewHolder holder, int position) {
            holder.bind(mModel.get(position), position);
        }

        @Override
        public void onViewRecycled(@NonNull ShelfViewHolder holder) {
            // Give the cards back to the shared pool
            holder.mItems.setAdapter(null);
        }

        @Override
        public int getItemCount() {
            return mModel.size();
        }
    }

    private final class ShelfViewHolder extends RecyclerView.ViewHolder {
        private final TextView mTitle;
        private final HorizontalGridView mItems;
        private boolean mIsFocused;
        private boolean mIsShorts;
        private int mShelfPosition;

        ShelfViewHolder(View view) {
            super(view);
            mTitle = view.findViewById(R.id.modern_shelf_title);
            mItems = view.findViewById(R.id.modern_shelf_items);
            mItems.setHorizontalSpacing(mTileGap);
            mItems.setRecycledViewPool(mCardPool);
            // The row is clipped a little before the content start: room for the focus ring,
            // previous tiles never slide under the navigation rail
            int clipRoom = getResources().getDimensionPixelSize(R.dimen.modern_tile_clip_room);
            // Hybrid skin: room below the tiles too, for the focus ring around the text area at the bottom of a card. And at
            // the end: the focused tile scrolled in at the end of the screen keeps its ring
            mItems.setPadding(clipRoom, mItems.getPaddingTop(), mHybrid ? clipRoom : mItems.getPaddingRight(), mRingRoom);
            ViewGroup.MarginLayoutParams itemsParams = (ViewGroup.MarginLayoutParams) mItems.getLayoutParams();
            itemsParams.leftMargin = mContentLeft - clipRoom;
            mItems.setLayoutParams(itemsParams);
            ViewGroup.MarginLayoutParams titleParams = (ViewGroup.MarginLayoutParams) mTitle.getLayoutParams();
            titleParams.leftMargin = mContentLeft;
            titleParams.setMarginStart(mContentLeft);
            mTitle.setLayoutParams(titleParams);
            if (mHybrid) {
                // The tiles stay in place while the focus moves over them: the row scrolls only when the focused tile would
                // leave the screen, just enough to show it, so the tiles cut at the start or the end show there are more (the
                // keys of the grids are aligned by default, see BaseGridView.dispatchKeyEvent)
                mItems.setKeyFocusScrollStrategy(BaseGridView.FOCUS_SCROLL_ITEM);
                // The tile past the end is laid out too: the focus moves to it (and the row scrolls) when it's out of the screen
                mItems.setExtraLayoutSpace(mWidth + mTileGap);
            }
            mItems.setWindowAlignment(BaseGridView.WINDOW_ALIGN_NO_EDGE);
            mItems.setWindowAlignmentOffset(clipRoom);
            mItems.setWindowAlignmentOffsetPercent(BaseGridView.WINDOW_ALIGN_OFFSET_PERCENT_DISABLED);
            mItems.setItemAlignmentOffset(0);
            mItems.setItemAlignmentOffsetPercent(0);
            mItems.setOnChildViewHolderSelectedListener(new OnChildViewHolderSelectedListener() {
                @Override
                public void onChildViewHolderSelected(RecyclerView parent, RecyclerView.ViewHolder child, int position, int subposition) {
                    onItemSelected(position);
                }
            });
        }

        void bind(ShelfListModel.Shelf shelf, int position) {
            mShelfPosition = position;
            mIsShorts = shelf.isShorts();
            // The hybrid skin as the classic rows: the title as it comes (e.g. "AI", never "Ai")
            mTitle.setText(mHybrid ? shelf.getTitle() : ModernText.sentenceCase(shelf.getTitle()));
            mTitle.setVisibility(shelf.getTitle() == null ? View.GONE : View.VISIBLE);

            ItemBridgeAdapter bridge = new ItemBridgeAdapter(shelf.getAdapter());
            bridge.setAdapterListener(new ItemBridgeAdapter.AdapterListener() {
                @Override
                public void onBind(ItemBridgeAdapter.ViewHolder viewHolder) {
                    applyCardSize(viewHolder.itemView, mIsFocused, mIsShorts);
                    viewHolder.itemView.setOnClickListener(v -> mPresenter.onVideoItemClicked((Video) viewHolder.getItem()));
                }
            });
            mItems.setAdapter(bridge);
            applyFocusedState(position == mFocusedShelf);
        }

        void applyFocusedState(boolean focused) {
            mIsFocused = focused;
            mTitle.setTextColor(focused ? mHeaderFocusedColor : mHeaderColor);

            boolean big = focused && mEnlargeFocusedShelf;
            int rowHeight = (mIsShorts ? mShortsHeight : isChannelShelf() ? mChannelSize : isFilmShelf() ? ModernVideoCard.posterHeight(mWidth)
                    : big ? mFocusedThumbHeight : mTileThumbHeight) + mTextArea;
            mItems.setRowHeight(rowHeight);
            ViewGroup.LayoutParams params = mItems.getLayoutParams();
            params.height = rowHeight + mTileTopMargin + mRingRoom;
            mItems.setLayoutParams(params);

            for (int i = 0; i < mItems.getChildCount(); i++) {
                applyCardSize(mItems.getChildAt(i), focused, mIsShorts);
            }
        }

        private boolean isFilmShelf() {
            int position = getAdapterPosition();

            if (position == RecyclerView.NO_POSITION || position >= mModel.size()) {
                return false;
            }

            VideoGroupObjectAdapter adapter = mModel.get(position).getAdapter();
            return adapter.size() > 0 && ModernVideoCard.isFilm((Video) adapter.get(0));
        }

        private boolean isChannelShelf() {
            int position = getAdapterPosition();

            if (position == RecyclerView.NO_POSITION || position >= mModel.size()) {
                return false;
            }

            VideoGroupObjectAdapter adapter = mModel.get(position).getAdapter();
            return adapter.size() > 0 && ModernVideoCard.kindOf((Video) adapter.get(0)) == ModernVideoCard.KIND_CHANNEL;
        }

        private void onItemSelected(int position) {
            int shelfPosition = getAdapterPosition();

            if (shelfPosition == RecyclerView.NO_POSITION || shelfPosition >= mModel.size() || !mItems.hasFocus()) {
                return;
            }

            ShelfListModel.Shelf shelf = mModel.get(shelfPosition);

            if (position < 0 || position >= shelf.getAdapter().size()) {
                return;
            }

            Video video = (Video) shelf.getAdapter().get(position);
            mPresenter.onVideoItemSelected(video);

            // As the classic rows (see RowContinuation): moving right, the next page is loaded well before the end
            Video last = (Video) shelf.getAdapter().get(shelf.getAdapter().size() - 1);
            int continuation = mContinuation.onItemSelected(shelf.getAdapter(), position);

            if (continuation == RowContinuation.END) {
                mPresenter.onScrollEnd(last);
            } else if (continuation == RowContinuation.NEAR_END) {
                mPresenter.onScrollNearEnd(last);
            }
        }
    }
}
