package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;

import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;

import java.io.IOException;
import java.util.concurrent.atomic.AtomicReference;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;
import static org.junit.Assert.fail;

/** The server's Continue watching list on this TV: what a refresh parses, what it keeps, and what a failure leaves. */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotFilmsContinueTest {
    private static final String ETAG = "\"list-1\"";
    private static final String BODY = "{\"seq\":42,\"generated_ms\":1700000000000,\"more\":false,\"items\":["
            + "{\"title_id\":\"tt0112442\",\"type\":\"movie\",\"name\":\"One\",\"poster\":\"https://p/1.jpg\",\"kind\":\"resume\",\"id\":\"tt0112442\",\"season\":0,\"episode\":0,\"episode_title\":\"\",\"position_ms\":1200000,\"duration_ms\":6000000,\"updated_ms\":1699999000000,\"device\":\"Living room\",\"reason\":null},"
            + "{\"title_id\":\"tt0573315\",\"type\":\"series\",\"name\":\"Show\",\"poster\":\"https://p/2.jpg\",\"kind\":\"next\",\"id\":\"tt0573315:1:13\",\"season\":1,\"episode\":13,\"episode_title\":\"The One\",\"position_ms\":0,\"duration_ms\":0,\"updated_ms\":1699998000000,\"device\":\"Den\",\"reason\":null},"
            + "{\"title_id\":\"tt0096697\",\"type\":\"series\",\"name\":\"Other\",\"poster\":\"\",\"kind\":\"finished_unknown\",\"id\":\"tt0096697:2:12\",\"season\":2,\"episode\":12,\"episode_title\":\"\",\"position_ms\":2700000,\"duration_ms\":2700000,\"updated_ms\":1699997000000,\"device\":\"Stremio\",\"reason\":\"episodes_unknown\"}"
            + "],\"hidden\":[{\"title_id\":\"tt0111161\",\"name\":\"Shawshank\",\"reason\":\"film_finished\"}]}";
    private UtubotFilmsContinue mContinue;

    @Before
    public void setUp() {
        Context context = RuntimeEnvironment.application;
        context.getSharedPreferences("utubot_films_continue", Context.MODE_PRIVATE).edit().clear().commit();
        mContinue = new UtubotFilmsContinue(context);
    }

    private static UtubotFilmsContinue.Source source(String body, String etag) {
        return ifNoneMatch -> new UtubotClient.ContinueCache(body, etag, false);
    }

    @Test
    public void parseGivesTheFieldsOfOneCardOfEachKind() throws Exception {
        UtubotFilmsContinue.Parsed parsed = UtubotFilmsContinue.parse(BODY);

        assertEquals(42, parsed.seq);
        assertEquals(1, parsed.hiddenCount);
        assertEquals(3, parsed.items.size());

        UtubotFilmsContinue.Card resume = parsed.items.get(0);
        assertEquals("tt0112442", resume.titleId);
        assertEquals("movie", resume.type);
        assertEquals("One", resume.name);
        assertEquals("https://p/1.jpg", resume.poster);
        assertEquals("resume", resume.kind);
        assertEquals("tt0112442", resume.id);
        assertEquals(0, resume.season);
        assertEquals(0, resume.episode);
        assertEquals("", resume.episodeTitle);
        assertEquals(1200000, resume.positionMs);
        assertEquals(6000000, resume.durationMs);
        assertEquals(1699999000000L, resume.updatedMs);
        assertEquals("Living room", resume.device);
        assertNull(resume.reason);

        UtubotFilmsContinue.Card next = parsed.items.get(1);
        assertEquals("tt0573315", next.titleId);
        assertEquals("series", next.type);
        assertEquals("Show", next.name);
        assertEquals("next", next.kind);
        assertEquals("tt0573315:1:13", next.id);
        assertEquals(1, next.season);
        assertEquals(13, next.episode);
        assertEquals("The One", next.episodeTitle);
        assertEquals(0, next.positionMs);
        assertEquals(0, next.durationMs);
        assertEquals(1699998000000L, next.updatedMs);
        assertEquals("Den", next.device);
        assertNull(next.reason);

        UtubotFilmsContinue.Card finished = parsed.items.get(2);
        assertEquals("tt0096697", finished.titleId);
        assertEquals("finished_unknown", finished.kind);
        assertEquals("tt0096697:2:12", finished.id);
        assertEquals(2, finished.season);
        assertEquals(12, finished.episode);
        assertEquals(2700000, finished.positionMs);
        assertEquals(2700000, finished.durationMs);
        assertEquals("Stremio", finished.device);
        assertEquals("episodes_unknown", finished.reason);
    }

    @Test
    public void anUnknownKindAndKeyKeepTheCard() throws Exception {
        String body = "{\"seq\":1,\"items\":[{\"title_id\":\"tt1\",\"type\":\"movie\",\"name\":\"One\",\"kind\":\"later\",\"id\":\"tt1\",\"season\":0,\"episode\":0,\"episode_title\":\"\",\"position_ms\":0,\"duration_ms\":0,\"updated_ms\":0,\"device\":\"\",\"reason\":null,\"future_key\":\"x\"}],\"hidden\":[]}";

        UtubotFilmsContinue.Parsed parsed = UtubotFilmsContinue.parse(body);

        assertEquals(1, parsed.items.size());
        assertEquals("later", parsed.items.get(0).kind);
        assertEquals("One", parsed.items.get(0).name);
        assertEquals(0, parsed.hiddenCount);
    }

    @Test
    public void theCopySurvivesANewInstance() throws IOException {
        assertTrue("the first list changes it from nothing", mContinue.refresh(source(BODY, ETAG)));

        UtubotFilmsContinue again = new UtubotFilmsContinue(RuntimeEnvironment.application);
        UtubotFilmsContinue.Parsed stored = again.stored();

        assertEquals(3, stored.items.size());
        assertEquals("tt0112442", stored.items.get(0).titleId);
        assertEquals(42, stored.seq);
        assertEquals(1, stored.hiddenCount);
        assertEquals(ETAG, again.etag());
        assertTrue(again.fetchedAtMs() > 0);

        AtomicReference<String> sent = new AtomicReference<>();
        again.refresh(ifNoneMatch -> {
            sent.set(ifNoneMatch);

            return new UtubotClient.ContinueCache(null, ETAG, true);
        });

        assertEquals("the next request carries the stored ETag", ETAG, sent.get());
    }

    @Test
    public void a304KeepsTheCopyAndOnlyMovesTheTime() throws IOException {
        mContinue.refresh(source(BODY, ETAG));
        long fetchedAt = mContinue.fetchedAtMs();

        assertFalse(mContinue.refresh(ifNoneMatch -> new UtubotClient.ContinueCache(null, ETAG, true)));

        UtubotFilmsContinue again = new UtubotFilmsContinue(RuntimeEnvironment.application);

        assertEquals(3, again.stored().items.size());
        assertEquals(ETAG, again.etag());
        assertTrue(again.fetchedAtMs() >= fetchedAt);
    }

    @Test
    public void theSameListAgainIsNotAChangeAndANewListIs() throws IOException {
        assertTrue(mContinue.refresh(source(BODY, ETAG)));
        assertFalse("the same list again changes nothing", mContinue.refresh(source(BODY, ETAG)));

        String other = BODY.replace("\"name\":\"One\"", "\"name\":\"Two\"");

        assertTrue("a new list changes it", mContinue.refresh(source(other, "\"list-2\"")));
        assertEquals("\"list-2\"", new UtubotFilmsContinue(RuntimeEnvironment.application).etag());
    }

    @Test
    public void aFailedRefreshKeepsTheCopyAndItsTime() throws IOException {
        mContinue.refresh(source(BODY, ETAG));
        long fetchedAt = mContinue.fetchedAtMs();

        try {
            mContinue.refresh(ifNoneMatch -> {
                throw new IOException("The backend could not be reached");
            });
            fail("a failed refresh says so");
        } catch (IOException expected) {
            // the copy and its time stay
        }

        UtubotFilmsContinue again = new UtubotFilmsContinue(RuntimeEnvironment.application);

        assertEquals(3, again.stored().items.size());
        assertEquals(ETAG, again.etag());
        assertEquals(fetchedAt, again.fetchedAtMs());
    }
}