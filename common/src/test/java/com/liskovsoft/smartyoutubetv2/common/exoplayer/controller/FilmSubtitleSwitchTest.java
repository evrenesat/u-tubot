package com.liskovsoft.smartyoutubetv2.common.exoplayer.controller;

import android.content.Context;
import android.net.Uri;

import com.google.android.exoplayer2.C;
import com.google.android.exoplayer2.Format;
import com.google.android.exoplayer2.source.MediaSource;
import com.google.android.exoplayer2.source.MergingMediaSource;
import com.google.android.exoplayer2.source.SingleSampleMediaSource;
import com.google.android.exoplayer2.upstream.DefaultDataSourceFactory;
import com.google.android.exoplayer2.util.MimeTypes;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.listener.PlayerEventListener;
import com.liskovsoft.smartyoutubetv2.common.exoplayer.controller.ExoPlayerController.FilmSubtitle;
import com.liskovsoft.smartyoutubetv2.common.exoplayer.selector.ExoFormatItem;
import com.liskovsoft.smartyoutubetv2.common.exoplayer.selector.FormatItem;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmPlay;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmSubtitlePrefs;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmSubtitles;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmSubtitles.Choice;

import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;
import org.robolectric.util.ReflectionHelpers;

import java.io.File;
import java.lang.reflect.Proxy;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.ArrayList;
import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertSame;
import static org.junit.Assert.assertTrue;

/**
 * A subtitle switch of a film must not open its source again: that drops the buffer and is the stall on the TV (UTB-1247, after
 * UTB-1017). The rules below say when the open source already carries the subtitle (then selecting its track is enough), what the list
 * of the carried ones keeps, which subtitle a film carries from its first source, and which open source the track selector filters.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class FilmSubtitleSwitchTest {
    private static final File FIRST = new File("utubot_film_subtitles/en.vtt");
    private static final File SECOND = new File("utubot_film_subtitles/fr.vtt");
    private static final File DELAYED = new File("utubot_film_subtitles/en.-500.vtt");
    private static final String EN = "utubot:film:en";
    private static final String FR = "utubot:film:fr";
    private Context mContext;
    private ExoPlayerController mController;

    @Before
    public void setUp() {
        mContext = RuntimeEnvironment.getApplication();
        PlayerEventListener listener = (PlayerEventListener) Proxy.newProxyInstance(PlayerEventListener.class.getClassLoader(),
                new Class<?>[]{PlayerEventListener.class}, (proxy, method, args) -> method.getReturnType() == boolean.class ? false : null);
        mController = new ExoPlayerController(mContext, listener);
    }

    @Test
    public void theFileAndTrackTheSourceCarries_isFound() {
        List<FilmSubtitle> attached = attached(subtitle(FIRST, "en"));

        assertSame(attached.get(0), ExoPlayerController.findFilmSubtitle(attached, FIRST, EN));
    }

    @Test
    public void anotherFile_isNotFound_soTheSourceIsOpenedWithIt() {
        List<FilmSubtitle> attached = attached(subtitle(FIRST, "en"));

        assertNull(ExoPlayerController.findFilmSubtitle(attached, SECOND, EN));
    }

    @Test
    public void anotherTrack_isNotFound() {
        List<FilmSubtitle> attached = attached(subtitle(FIRST, "en"));

        assertNull(ExoPlayerController.findFilmSubtitle(attached, FIRST, FR));
    }

    @Test
    public void anEmptyList_carriesNothing() {
        assertNull(ExoPlayerController.findFilmSubtitle(new ArrayList<>(), FIRST, EN));
    }

    /** Another delay of a subtitle is another file of the same track: the source carries one file per track */
    @Test
    public void anotherDelayOfTheSameTrack_takesItsPlace() {
        List<FilmSubtitle> attached = attached(subtitle(FIRST, "en"));
        ExoPlayerController.attachFilmSubtitle(attached, subtitle(DELAYED, "en"), 4);

        assertEquals(1, attached.size());
        assertSame(DELAYED, attached.get(0).file);
        assertNull(ExoPlayerController.findFilmSubtitle(attached, FIRST, EN));
        assertNotNull(ExoPlayerController.findFilmSubtitle(attached, DELAYED, EN));
    }

    @Test
    public void theOtherTracksStay() {
        List<FilmSubtitle> attached = attached(subtitle(FIRST, "en"), subtitle(SECOND, "fr"));
        ExoPlayerController.attachFilmSubtitle(attached, subtitle(new File("utubot_film_subtitles/de.vtt"), "de"), 4);

        assertEquals(3, attached.size());
        assertNotNull(ExoPlayerController.findFilmSubtitle(attached, FIRST, EN));
        assertNotNull(ExoPlayerController.findFilmSubtitle(attached, SECOND, FR));
    }

    @Test
    public void pastTheLimit_theOldestGoes() {
        List<FilmSubtitle> attached = new ArrayList<>();

        for (String lang : new String[]{"en", "fr", "de", "es", "it"}) {
            ExoPlayerController.attachFilmSubtitle(attached, subtitle(new File("utubot_film_subtitles/" + lang + ".vtt"), lang), 4);
        }

        assertEquals(4, attached.size());
        assertEquals(FR, attached.get(0).id);
        assertEquals("utubot:film:it", attached.get(3).id);
    }

    @Test
    public void theOneJustPicked_isNeverDropped() {
        List<FilmSubtitle> attached = attached(subtitle(FIRST, "en"));
        ExoPlayerController.attachFilmSubtitle(attached, subtitle(SECOND, "fr"), 1);

        assertEquals(1, attached.size());
        assertSame(SECOND, attached.get(0).file);
    }

    @Test
    public void aFilmWhoseSubtitleIsOnTheTv_carriesItFromTheFirstSource() throws Exception {
        UtubotFilmPlay film = film("tt0111161");
        File file = onTv(film, "en", "en");
        new UtubotFilmSubtitles.Store(mContext).set(film.progressId, new Choice(Choice.EXTERNAL, "en", "en", 0));

        mController.setVideo(Video.fromFilm(film));
        FilmSubtitle carried = carried();

        assertNotNull(carried);
        assertEquals(file, carried.file);
        assertEquals(EN, carried.id);
        assertEquals("en", carried.format.language);
    }

    /** The pick is kept with its delay: the file the title carries is the plain one, the delay is the renderer's timing map (b3) */
    @Test
    public void aDelayedPick_carriesThePlainFileAndKeepsTheDelayAsTiming() throws Exception {
        UtubotFilmPlay film = film("tt0111161");
        File file = onTv(film, "en", "en");
        new UtubotFilmSubtitles.Store(mContext).set(film.progressId, new Choice(Choice.EXTERNAL, "en", "en", -500));

        mController.setVideo(Video.fromFilm(film));

        assertEquals(file, carried().file);
        assertEquals(-500, ReflectionHelpers.<Long>getField(mController, "mFilmTimingOffsetMs").longValue());
        assertEquals(1, ReflectionHelpers.getField(mController, "mFilmTimingScale"), 0.0);
    }

    @Test
    public void aFilmWhoseSubtitleIsNotDownloaded_carriesNothing() {
        UtubotFilmPlay film = film("tt0111161");
        new UtubotFilmSubtitles.Store(mContext).set(film.progressId, new Choice(Choice.EXTERNAL, "en", "en", 0));

        mController.setVideo(Video.fromFilm(film));

        assertNull(carried());
    }

    @Test
    public void aFilmWithATrackOfTheFile_carriesNothing() {
        UtubotFilmPlay film = film("tt0111161");
        new UtubotFilmSubtitles.Store(mContext).set(film.progressId, new Choice(Choice.EMBEDDED, "2", "en", 0));

        mController.setVideo(Video.fromFilm(film));

        assertNull(carried());
    }

    @Test
    public void aFilmWithSubtitlesOff_carriesNothing() {
        UtubotFilmPlay film = film("tt0111161");
        new UtubotFilmSubtitles.Store(mContext).set(film.progressId, new Choice(Choice.OFF, "", "", 0));

        mController.setVideo(Video.fromFilm(film));

        assertNull(carried());
    }

    /**
     * While the account default is off nothing is carried, whatever the title remembers: the carried track would come back at the
     * next track change after the controller had turned subtitles off (UTB-1319).
     */
    @Test
    public void aFilmWithTheAccountOff_carriesNothingThoughItsPickIsOnTheTv() throws Exception {
        UtubotFilmPlay film = film("tt0111161");
        onTv(film, "en", "en");
        new UtubotFilmSubtitles.Store(mContext).set(film.progressId, new Choice(Choice.EXTERNAL, "en", "en", 0));
        new UtubotFilmSubtitlePrefs(mContext).setDefault(new UtubotFilmSubtitlePrefs.Entry(false, "en", null));

        mController.setVideo(Video.fromFilm(film));

        assertNull(carried());
    }

    @Test
    public void aFilmWithNoPick_carriesNothing() {
        mController.setVideo(Video.fromFilm(film("tt0111161")));

        assertNull(carried());
    }

    /** The rule the film's first source reads: only a subtitle from the internet is carried, and only when its file is there */
    @Test
    public void theCarriedChoice_isOnlyAnInternetOne() throws Exception {
        UtubotFilmPlay film = film("tt0111161");
        UtubotFilmSubtitles.Store store = new UtubotFilmSubtitles.Store(mContext);
        assertNull(UtubotFilmSubtitles.carriedChoice(mContext, film, "en"));
        store.set(film.progressId, new Choice(Choice.OFF, "", "", 0));
        assertNull(UtubotFilmSubtitles.carriedChoice(mContext, film, "en"));
        store.set(film.progressId, new Choice(Choice.EMBEDDED, "2", "en", 0));
        assertNull(UtubotFilmSubtitles.carriedChoice(mContext, film, "en"));
        store.set(film.progressId, new Choice(Choice.EXTERNAL, "en", "en", 0));
        assertNull(UtubotFilmSubtitles.carriedChoice(mContext, film, "en")); // its file is not on the TV
        File file = onTv(film, "en", "en");
        Choice carried = UtubotFilmSubtitles.carriedChoice(mContext, film, "en");
        assertNotNull(carried);
        assertEquals("en", carried.id);
        assertEquals(file, UtubotFilmSubtitles.file(mContext, film.videoId(), carried.id));
        assertNull(UtubotFilmSubtitles.carriedChoice(mContext, null, "en"));
    }

    /**
     * A subtitle this release ended up with last time, in the language the account asks now, is carried from its first source: no ask
     * at startup and no source opened again while it plays (UTB-1654).
     */
    @Test
    public void theSubtitleThisReleaseEndedUpWith_carriesItFromTheFirstSource() throws Exception {
        UtubotFilmPlay film = film("tt0111161");
        File file = onTv(film, "en", "en");
        new UtubotFilmSubtitlePrefs(mContext).setDefault(new UtubotFilmSubtitlePrefs.Entry(true, "en", null));
        UtubotFilmSubtitles.Resolved.set(mContext, film.progressId, "en", new Choice(Choice.EXTERNAL, "en", "en", 0));

        mController.setVideo(Video.fromFilm(film));
        FilmSubtitle carried = carried();

        assertNotNull(carried);
        assertEquals(file, carried.file);
        assertEquals(EN, carried.id);
        assertEquals("en", carried.format.language);
    }

    /** Another language is another subtitle: the account's language is asked again and the source opened once for it */
    @Test
    public void aSubtitleResolvedForAnotherLanguage_carriesNothing() throws Exception {
        UtubotFilmPlay film = film("tt0111161");
        onTv(film, "fr", "fr");
        new UtubotFilmSubtitlePrefs(mContext).setDefault(new UtubotFilmSubtitlePrefs.Entry(true, "en", null));
        UtubotFilmSubtitles.Resolved.set(mContext, film.progressId, "fr", new Choice(Choice.EXTERNAL, "fr", "fr", 0));

        mController.setVideo(Video.fromFilm(film));

        assertNull(carried());
    }

    /** The file is gone (the cache was cleaned): the subtitle is resolved again while the film plays */
    @Test
    public void aResolvedSubtitleWhoseFileIsGone_carriesNothing() {
        UtubotFilmPlay film = film("tt0111161");
        new UtubotFilmSubtitlePrefs(mContext).setDefault(new UtubotFilmSubtitlePrefs.Entry(true, "en", null));
        UtubotFilmSubtitles.Resolved.set(mContext, film.progressId, "en", new Choice(Choice.EXTERNAL, "en", "en", 0));

        mController.setVideo(Video.fromFilm(film));

        assertNull(carried());
    }

    /** A track of the file is the viewer's pick: nothing from the internet is carried over it */
    @Test
    public void aPickOfATrackOfTheFile_carriesNothingThoughASubtitleIsResolved() throws Exception {
        UtubotFilmPlay film = film("tt0111161");
        onTv(film, "en", "en");
        new UtubotFilmSubtitlePrefs(mContext).setDefault(new UtubotFilmSubtitlePrefs.Entry(true, "en", null));
        UtubotFilmSubtitles.Resolved.set(mContext, film.progressId, "en", new Choice(Choice.EXTERNAL, "en", "en", 0));
        new UtubotFilmSubtitles.Store(mContext).set(film.progressId, new Choice(Choice.EMBEDDED, "2", "en", 0));

        mController.setVideo(Video.fromFilm(film));

        assertNull(carried());
    }

    /** The viewer turned this title off: the subtitle it ended up with before is not carried back over that */
    @Test
    public void aTitleTurnedOff_carriesNothingThoughASubtitleIsOnTheTv() throws Exception {
        UtubotFilmPlay film = film("tt0111161");
        onTv(film, "en", "en");
        new UtubotFilmSubtitlePrefs(mContext).setDefault(new UtubotFilmSubtitlePrefs.Entry(true, "en", null));
        UtubotFilmSubtitles.Resolved.set(mContext, film.progressId, "en", new Choice(Choice.EXTERNAL, "en", "en", 0));
        new UtubotFilmSubtitles.Store(mContext).set(film.progressId, new Choice(Choice.OFF, "", "", 0));

        mController.setVideo(Video.fromFilm(film));

        assertNull(carried());
    }

    /** An episode's own entry comes first; the series' entry names the language, and the release's own resolved subtitle is the file */
    @Test
    public void anEpisodeCarriesTheSubtitleResolvedForItsSeriesLanguage() throws Exception {
        UtubotFilmPlay episode = new UtubotFilmPlay("tt0111161:1:2", "series", "tt0111161", "The Film", null, 1, 2,
                "https://h/e2.mkv", "Film 1080p", 0, 0);
        File file = onTv(episode, "en", "en");
        new UtubotFilmSubtitlePrefs(mContext).setDefault(new UtubotFilmSubtitlePrefs.Entry(true, "en", null));
        new UtubotFilmSubtitles.Store(mContext).set(episode.titleId, new Choice(Choice.EXTERNAL, "", "en", 0));
        UtubotFilmSubtitles.Resolved.set(mContext, episode.progressId, "en", new Choice(Choice.EXTERNAL, "en", "en", 0));

        mController.setVideo(Video.fromFilm(episode));

        assertEquals(file, carried().file);
    }

    @Test
    public void aVideo_carriesNothing() {
        Video video = new Video();
        video.videoId = "Lqig_Ui9Hh0";

        mController.setVideo(video);

        assertNull(carried());
    }

    /** The subtitle of the title before belongs to it: the next one opens without it until its own pick is applied */
    @Test
    public void anotherVideo_dropsWhatThePreviousOneCarried() throws Exception {
        UtubotFilmPlay first = film("tt0111161");
        onTv(first, "en", "en");
        new UtubotFilmSubtitles.Store(mContext).set(first.progressId, new Choice(Choice.EXTERNAL, "en", "en", 0));
        mController.setVideo(Video.fromFilm(first));
        assertNotNull(carried());

        mController.setVideo(Video.fromFilm(film("tt0113277")));

        assertNull(carried());
        assertTrue(attached().isEmpty());
    }

    /** Without a player there is no source to open: the pick is kept for the source that comes */
    @Test
    public void setFilmSubtitleWithoutAPlayer_onlyKeepsThePick() {
        mController.setFilmSubtitle(FIRST, "en", "en");

        assertEquals(EN, carried().id);
        assertTrue(attached().isEmpty());

        mController.setFilmSubtitle(null, "", "");

        assertNull(carried());
    }

    /** The parts of a live source are filtered by codec and bitrate; a film's source with a subtitle merged in must not be */
    @Test
    public void aMergedLiveSource_isTheOneTheSelectorFilters() {
        MediaSource merged = merged();

        assertTrue(ExoPlayerController.isMergedLiveSource(merged, false));
        assertFalse(ExoPlayerController.isMergedLiveSource(merged, true));
        assertFalse(ExoPlayerController.isMergedLiveSource(null, false));
        assertFalse(ExoPlayerController.isMergedLiveSource(null, true));
    }

    /**
     * Two tracks of the file in one language (an English track and a forced or SDH one) are two picks: only the very track on the
     * player is "already selected", so the second one reaches the player instead of being dropped as a duplicate (UTB-2266).
     */
    @Test
    public void aSecondTrackOfTheFileInOneLanguage_isANewPick() {
        FormatItem first = ExoFormatItem.from(Format.createTextSampleFormat("3", MimeTypes.APPLICATION_SUBRIP, Format.NO_VALUE, "eng"));
        FormatItem second = ExoFormatItem.from(Format.createTextSampleFormat("4", MimeTypes.APPLICATION_SUBRIP, Format.NO_VALUE, "eng"));

        assertFalse(ExoPlayerController.isSelected(second, first));
        assertFalse(ExoPlayerController.isSelected(first, second));
        assertTrue(ExoPlayerController.isSelected(first, first));
        assertFalse(ExoPlayerController.isSelected(first, FormatItem.SUBTITLE_NONE));
    }

    /** The HQ track of the backend and a track of YouTube in the same language are not the same pick (the rule before UTB-2266) */
    @Test
    public void anHqTrackAndAYouTubeTrackOfOneLanguage_areNotTheSamePick() {
        FormatItem hq = ExoFormatItem.from(Format.createTextSampleFormat("utubot:v1:en", MimeTypes.TEXT_VTT, Format.NO_VALUE, "en"));
        FormatItem youTube = ExoFormatItem.from(Format.createTextSampleFormat("en", MimeTypes.TEXT_VTT, Format.NO_VALUE, "en"));

        assertFalse(ExoPlayerController.isSelected(hq, youTube));
        assertFalse(ExoPlayerController.isSelected(youTube, hq));
        assertTrue(ExoPlayerController.isSelected(hq, hq));
    }

    private MediaSource merged() {
        return new MergingMediaSource(new SingleSampleMediaSource.Factory(new DefaultDataSourceFactory(mContext, "utubot"))
                .createMediaSource(Uri.fromFile(FIRST), Format.createTextSampleFormat("t", MimeTypes.TEXT_VTT, Format.NO_VALUE, null),
                        C.TIME_UNSET));
    }

    private static List<FilmSubtitle> attached(FilmSubtitle... subtitles) {
        List<FilmSubtitle> attached = new ArrayList<>();

        for (FilmSubtitle subtitle : subtitles) {
            ExoPlayerController.attachFilmSubtitle(attached, subtitle, 4);
        }

        return attached;
    }

    private static FilmSubtitle subtitle(File file, String lang) {
        return FilmSubtitle.of(file, lang, lang);
    }

    private static UtubotFilmPlay film(String progressId) {
        return new UtubotFilmPlay(progressId, "movie", progressId, "The Film", null, 0, 0, "https://h/film.mkv", "Film 1080p", 0, 0);
    }

    /** The subtitle of a title as it is after it was downloaded: the plain file the picker hands to the player */
    private File onTv(UtubotFilmPlay film, String id, String lang) throws Exception {
        File file = UtubotFilmSubtitles.file(mContext, film.videoId(), id);
        File dir = file.getParentFile();

        if (dir != null && !dir.isDirectory()) {
            assertTrue(dir.mkdirs());
        }

        Files.write(file.toPath(), ("WEBVTT\n\n00:00:01.000 --> 00:00:04.000\nHello in " + lang + "\n").getBytes(StandardCharsets.UTF_8));

        return file;
    }

    private FilmSubtitle carried() {
        return ReflectionHelpers.getField(mController, "mFilmSubtitle");
    }

    @SuppressWarnings("unchecked")
    private List<FilmSubtitle> attached() {
        return (List<FilmSubtitle>) ReflectionHelpers.getField(mController, "mFilmAttached");
    }

}