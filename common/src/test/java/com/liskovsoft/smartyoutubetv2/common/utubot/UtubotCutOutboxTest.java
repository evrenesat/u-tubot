package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;
import android.content.SharedPreferences;

import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotCutOutbox.Item;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.CutRequest;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.FilmMeta;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.VideoMeta;

import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;

import java.io.IOException;
import java.util.ArrayList;
import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

/** A cut request is kept on the device until the backend confirms it or refuses it for good */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotCutOutboxTest {
    private SharedPreferences mPrefs;
    private IOException mFailure;
    private final List<String> mSent = new ArrayList<>();
    private final List<String> mDelivered = new ArrayList<>();
    private final List<String> mRefused = new ArrayList<>();

    @Before
    public void setUp() {
        Context context = RuntimeEnvironment.application;
        mPrefs = context.getSharedPreferences("utubot_cut_outbox_test", Context.MODE_PRIVATE);
        mPrefs.edit().clear().commit();
        mFailure = null;
    }

    private UtubotCutOutbox outbox() {
        return new UtubotCutOutbox(mPrefs, item -> {
            if (mFailure != null) {
                throw mFailure;
            }

            mSent.add(item.videoId + "/" + item.presetId);
            CutRequest request = new CutRequest();
            request.id = "req-" + mSent.size();

            return request;
        }, new UtubotCutOutbox.Listener() {
            @Override
            public void delivered(Item item, CutRequest request) {
                mDelivered.add(request.id);
            }

            @Override
            public void refused(Item item, String reason) {
                mRefused.add(reason);
            }
        }, false);
    }

    private static Item item(String video, String preset) {
        return new Item(video, preset, null, "quick", null, false, "A film", null, 1);
    }

    @Test
    public void aRequestIsSavedAndSentWhenTheServerAnswers() {
        UtubotCutOutbox box = outbox();
        box.enqueue(item("f1", "cut-skim-film"), 0);

        assertEquals(1, box.items().size());
        assertEquals(Long.MAX_VALUE, box.process(0));
        assertEquals(1, mDelivered.size());
        assertTrue(box.items().isEmpty());
    }

    @Test
    public void theSamePressTwiceIsOneRequest() {
        UtubotCutOutbox box = outbox();
        box.enqueue(item("f1", "cut-skim-film"), 0);
        box.enqueue(item("f1", "cut-skim-film"), 1);
        box.enqueue(item("f1", "cut-highlights-5"), 1);

        assertEquals(2, box.items().size());
    }

    @Test
    public void aServerThatIsDownIsTriedAgainWithGrowingPauses() {
        mFailure = new IOException("Failed to connect");
        UtubotCutOutbox box = outbox();
        box.enqueue(item("f1", "cut-skim-film"), 0);

        assertEquals(UtubotCutOutbox.FIRST_RETRY_MS, box.process(0));
        assertEquals(UtubotCutOutbox.FIRST_RETRY_MS, box.process(UtubotCutOutbox.FIRST_RETRY_MS - 1)); // not due: nothing is tried
        assertEquals(0, mSent.size());

        long second = UtubotCutOutbox.FIRST_RETRY_MS + UtubotCutOutbox.backoffMs(2);
        assertEquals(second, box.process(UtubotCutOutbox.FIRST_RETRY_MS));
        assertEquals(1, box.items().size());
        assertFalse(box.items().get(0).isFailed());

        mFailure = null;
        box.process(second);
        assertEquals(1, mDelivered.size());
        assertTrue(box.items().isEmpty());
    }

    @Test
    public void thePauseGrowsToACeiling() {
        assertEquals(5_000, UtubotCutOutbox.backoffMs(1));
        assertEquals(15_000, UtubotCutOutbox.backoffMs(2));
        assertEquals(45_000, UtubotCutOutbox.backoffMs(3));
        assertEquals(UtubotCutOutbox.MAX_RETRY_MS, UtubotCutOutbox.backoffMs(30));
    }

    @Test
    public void theListSurvivesARestartWithItsFacts() {
        mFailure = new IOException("down");
        VideoMeta meta = new VideoMeta();
        meta.title = "Eternal";
        meta.film = new FilmMeta();
        meta.film.sourceKey = "imdb:tt0338013";
        meta.film.releaseKey = "[RD+] Torrentio 1080p|1883000000";
        meta.film.releaseDurationMs = 6_000_000;
        UtubotCutOutbox first = outbox();
        first.enqueue(new Item("f1", "cut-skim-film", null, "quick", null, false, "Eternal", meta, 5), 0);
        first.process(0);

        UtubotCutOutbox second = outbox(); // a new process reads the same file
        assertEquals(1, second.items().size());
        Item kept = second.items().get(0);
        assertEquals(1, kept.attempts());
        assertEquals("imdb:tt0338013", kept.meta.film.sourceKey);
        assertEquals("[RD+] Torrentio 1080p|1883000000", kept.meta.film.releaseKey);
        assertEquals(6_000_000, kept.meta.film.releaseDurationMs);

        mFailure = null;
        second.process(UtubotCutOutbox.FIRST_RETRY_MS);
        assertEquals(1, mDelivered.size());
    }

    @Test
    public void aClientErrorIsKeptWithItsReasonAndNotTriedAgain() {
        mFailure = new UtubotClient.HttpException(400, "the id does not belong to this film release");
        UtubotCutOutbox box = outbox();
        box.enqueue(item("f1", "cut-skim-film"), 0);

        assertEquals(Long.MAX_VALUE, box.process(0));
        assertEquals(1, mRefused.size());
        Item kept = box.items().get(0);
        assertTrue(kept.isFailed());
        assertEquals("the id does not belong to this film release", kept.error());

        mFailure = null;
        assertEquals(Long.MAX_VALUE, box.process(10 * UtubotCutOutbox.MAX_RETRY_MS));
        assertEquals(0, mSent.size());

        box.enqueue(item("f1", "cut-skim-film"), 20); // the viewer asks again
        box.process(20);
        assertEquals(1, mDelivered.size());
        assertTrue(box.items().isEmpty());
    }

    @Test
    public void serverErrorsAndFixableAnswersAreTriedAgain() {
        assertTrue(UtubotCutOutbox.isPermanent(new UtubotClient.HttpException(404, "x")));
        assertFalse(UtubotCutOutbox.isPermanent(new UtubotClient.HttpException(500, "x")));
        assertFalse(UtubotCutOutbox.isPermanent(new UtubotClient.HttpException(503, "x")));
        assertFalse(UtubotCutOutbox.isPermanent(new UtubotClient.HttpException(429, "x")));
        assertFalse(UtubotCutOutbox.isPermanent(new UtubotClient.HttpException(408, "x")));
        assertFalse(UtubotCutOutbox.isPermanent(new UtubotClient.HttpException(401, "x")));
        assertFalse(UtubotCutOutbox.isPermanent(new IOException("timeout")));
    }

    @Test
    public void aPresetsRequestIsFoundForItsRow() {
        UtubotCutOutbox box = outbox();
        mFailure = new IOException("down");
        box.enqueue(item("f1", "cut-skim-film"), 0);
        box.process(0);

        assertNotNull(box.find("f1", "cut-skim-film", "quick", null));
        assertNull(box.find("f1", "cut-highlights-5", "quick", null));
        assertNull(box.find("f2", "cut-skim-film", "quick", null));
    }

    @Test
    public void theBackgroundSenderDeliversWithoutBeingAsked() throws Exception {
        java.util.concurrent.CountDownLatch sent = new java.util.concurrent.CountDownLatch(1);
        UtubotCutOutbox box = new UtubotCutOutbox(mPrefs, item -> {
            sent.countDown();
            CutRequest request = new CutRequest();
            request.id = "bg";

            return request;
        }, new UtubotCutOutbox.Listener() {
            @Override
            public void delivered(Item item, CutRequest request) {
                mDelivered.add(request.id);
            }

            @Override
            public void refused(Item item, String reason) {
            }
        });
        box.enqueue(item("f9", "cut-skim-film"), System.currentTimeMillis());

        assertTrue(sent.await(10, java.util.concurrent.TimeUnit.SECONDS));
    }
}
