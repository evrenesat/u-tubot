package com.liskovsoft.smartyoutubetv2.common.utubot;

import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotClient.HttpException;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmsProgress.Entry;

import java.io.IOException;
import java.util.List;

/** The server's watch progress through the backend client; a 400 is a refusal for good (see {@link UtubotFilmProgressSync.Refused}) */
public final class UtubotFilmProgressSource implements UtubotFilmProgressSync.Source {
    private static final int HTTP_BAD_REQUEST = 400;
    private final UtubotClient mClient;

    public UtubotFilmProgressSource(UtubotClient client) {
        mClient = client;
    }

    @Override
    public List<UtubotProgressConflicts.Conflict> put(List<Entry> items) throws IOException {
        try {
            return mClient.putProgress(items);
        } catch (HttpException e) {
            throw refusal(e);
        }
    }

    @Override
    public List<UtubotProgressConflicts.Conflict> conflicts() throws IOException {
        return mClient.progressConflicts();
    }

    @Override
    public Entry resolve(String id, String choice) throws IOException {
        try {
            return mClient.resolveProgressConflict(id, choice);
        } catch (HttpException e) {
            throw refusal(e);
        }
    }

    @Override
    public String conflictMode() throws IOException {
        return mClient.progressConflictMode();
    }

    @Override
    public void delete(String id) throws IOException {
        try {
            mClient.deleteProgress(id);
        } catch (HttpException e) {
            throw refusal(e);
        }
    }

    @Override
    public UtubotFilmProgressSync.Feed progress(long since) throws IOException {
        return mClient.progress(since);
    }

    private static IOException refusal(HttpException e) throws IOException {
        if (e.code == HTTP_BAD_REQUEST) {
            return new UtubotFilmProgressSync.Refused(e.getMessage());
        }

        throw e;
    }
}
