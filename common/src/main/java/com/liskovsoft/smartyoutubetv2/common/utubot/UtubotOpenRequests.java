package com.liskovsoft.smartyoutubetv2.common.utubot;

import androidx.annotation.Nullable;

import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.InboxItem;

/**
 * A request to open the Summary view or the AI answer, made from the video menu (a dialog over the browse screen). The screen
 * underneath opens it when it resumes; a request nobody took in time is dropped.
 */
public final class UtubotOpenRequests {
    public enum Kind {
        SUMMARY, ANSWER, INBOX
    }

    public static final class Request {
        public final Kind kind;
        public final Video video;
        /** The Inbox result the request carries, so a grouped tile's summary opens its primary prompt (UTB-3550) */
        @Nullable public final InboxItem item;
        private final long mCreatedMs;

        Request(Kind kind, Video video, @Nullable InboxItem item, long createdMs) {
            this.kind = kind;
            this.video = video;
            this.item = item;
            mCreatedMs = createdMs;
        }
    }

    public static final long EXPIRY_MS = 5_000;
    private Request mPending;

    public synchronized void post(Kind kind, Video video, long nowMs) {
        post(kind, video, null, nowMs);
    }

    public synchronized void post(Kind kind, Video video, @Nullable InboxItem item, long nowMs) {
        mPending = new Request(kind, video, item, nowMs);
    }

    /**
     * The request, once
     */
    @Nullable
    public synchronized Request take(long nowMs) {
        Request request = mPending;
        mPending = null;

        return request != null && nowMs - request.mCreatedMs <= EXPIRY_MS ? request : null;
    }

    public synchronized void clear() {
        mPending = null;
    }
}
