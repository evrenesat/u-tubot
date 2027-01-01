package com.liskovsoft.smartyoutubetv2.tv.presenter;

import android.content.Context;
import android.text.TextUtils;
import android.view.LayoutInflater;
import android.view.View;
import android.view.ViewGroup;
import android.widget.ImageView;
import android.widget.TextView;

import androidx.annotation.NonNull;
import androidx.leanback.widget.Presenter;

import com.bumptech.glide.Glide;
import com.bumptech.glide.load.engine.DiskCacheStrategy;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.interfaces.VideoGroupPresenter;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotInboxSection;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.InboxVideo;
import com.liskovsoft.smartyoutubetv2.tv.R;
import com.liskovsoft.smartyoutubetv2.tv.adapter.VideoGroupObjectAdapter;
import com.liskovsoft.smartyoutubetv2.tv.presenter.base.LongClickPresenter;

import java.util.ArrayList;
import java.util.List;

/**
 * The dense Inbox row (UTB-3550), shared by the modern and the classic skins: a small picture, title, channel, length, when,
 * what is ready and what is still being made with its progress. The summary-only rows carry the "Also looked at" heading on the
 * first one, and a long press opens the video menu (Hide video).
 */
public class InboxRowPresenter extends LongClickPresenter {
    private static final String SECONDARY_DELIM = " \u00b7 ";
    private final VideoGroupPresenter mPresenter;
    private VideoGroupObjectAdapter mAdapter;

    public InboxRowPresenter(VideoGroupPresenter presenter) {
        mPresenter = presenter;
        setOnItemViewLongPressedListener((viewHolder, item) -> {
            if (item instanceof Video) {
                mPresenter.onVideoItemLongClicked((Video) item);
            }
        });
    }

    public void setAdapter(VideoGroupObjectAdapter adapter) {
        mAdapter = adapter;
    }

    @NonNull
    @Override
    public ViewHolder onCreateViewHolder(ViewGroup parent) {
        View view = LayoutInflater.from(parent.getContext()).inflate(R.layout.modern_inbox_row, parent, false);
        return new ViewHolder(view);
    }

    @Override
    public void onBindViewHolder(ViewHolder viewHolder, Object item) {
        super.onBindViewHolder(viewHolder, item);
        bindRow((ViewGroup) viewHolder.view, (Video) item);
    }

    private void bindRow(ViewGroup row, Video video) {
        Context context = row.getContext();
        TextView heading = row.findViewById(R.id.modern_inbox_heading);
        TextView title = row.findViewById(R.id.modern_inbox_title);
        TextView meta = row.findViewById(R.id.modern_inbox_meta);
        TextView ready = row.findViewById(R.id.modern_inbox_ready);
        ImageView thumb = row.findViewById(R.id.modern_inbox_thumb);
        View unread = row.findViewById(R.id.modern_inbox_unread);

        heading.setText(R.string.utubot_inbox_also_looked_at);
        heading.setVisibility(isFirstSummaryOnly(video) ? View.VISIBLE : View.GONE);

        title.setText(video.title != null ? video.title : video.videoId);
        meta.setText(metaLine(context, video));
        ready.setText(video.secondTitle != null ? video.secondTitle : "");
        unread.setVisibility(video.inboxVideo != null && video.inboxVideo.unread ? View.VISIBLE : View.GONE);

        if (!TextUtils.isEmpty(video.cardImageUrl)) {
            Glide.with(context).load(video.cardImageUrl).diskCacheStrategy(DiskCacheStrategy.ALL).centerCrop().into(thumb);
        } else {
            thumb.setImageDrawable(null);
        }
    }

    private String metaLine(Context context, Video video) {
        List<String> parts = new ArrayList<>();
        InboxVideo tile = video.inboxVideo;
        String channel = video.author != null && !video.author.trim().isEmpty()
                ? video.author.trim()
                : (tile != null && tile.channel != null && !tile.channel.trim().isEmpty() ? tile.channel.trim() : null);
        if (channel != null) {
            parts.add(channel);
        }
        if (video.badge != null && !video.badge.trim().isEmpty()) {
            parts.add(video.badge.trim());
        }
        if (tile != null && tile.createdAt > 0) {
            parts.add(UtubotInboxSection.whenText(context, tile.createdAt, System.currentTimeMillis()));
        }
        return String.join(SECONDARY_DELIM, parts);
    }

    private boolean isFirstSummaryOnly(Video video) {
        return mAdapter != null && showsAlsoLookedAtHeading(video, mAdapter.getAll());
    }

    static boolean showsAlsoLookedAtHeading(Video video, List<Video> all) {
        if (!UtubotInboxSection.isSummaryOnly(video)) {
            return false;
        }
        int index = all.indexOf(video);
        if (index <= 0) {
            return index == 0;
        }
        return !UtubotInboxSection.isSummaryOnly(all.get(index - 1));
    }
}
