package com.liskovsoft.smartyoutubetv2.common.exoplayer.selector;

import android.net.Uri;

import com.google.android.exoplayer2.C;
import com.google.android.exoplayer2.Format;
import com.google.android.exoplayer2.extractor.Extractor;
import com.google.android.exoplayer2.extractor.ExtractorInput;
import com.google.android.exoplayer2.extractor.ExtractorOutput;
import com.google.android.exoplayer2.extractor.DefaultExtractorInput;
import com.google.android.exoplayer2.extractor.PositionHolder;
import com.google.android.exoplayer2.extractor.SeekMap;
import com.google.android.exoplayer2.extractor.TrackOutput;
import com.google.android.exoplayer2.extractor.mkv.MatroskaExtractor;
import com.google.android.exoplayer2.source.TrackGroup;
import com.google.android.exoplayer2.source.TrackGroupArray;
import com.google.android.exoplayer2.upstream.DataSpec;
import com.google.android.exoplayer2.upstream.FileDataSource;
import com.google.android.exoplayer2.util.ParsableByteArray;

import java.io.File;
import java.io.IOException;
import java.util.ArrayList;
import java.util.List;

/**
 * The tracks of the MKV files in {@code film_audio} (made by {@code scripts/make_film_audio_fixtures.sh}), read by the same Matroska
 * reader the player uses: what the player is really given for each track.
 */
final class FilmAudioFixtures {
    static final String MAIN_THEN_COMMENTARY = "main_then_commentary.mkv";
    static final String COMMENTARY_FIRST = "commentary_first.mkv";
    static final String TITLE_ONLY_COMMENTARY = "title_only_commentary.mkv";

    private FilmAudioFixtures() {
    }

    /** One track group per audio track, like the player makes for a file */
    static TrackGroupArray audioGroups(String name) throws Exception {
        List<TrackGroup> groups = new ArrayList<>();

        for (Format format : audioFormats(name)) {
            groups.add(new TrackGroup(format));
        }

        return new TrackGroupArray(groups.toArray(new TrackGroup[0]));
    }

    static List<Format> audioFormats(String name) throws Exception {
        File file = new File(FilmAudioFixtures.class.getClassLoader().getResource("film_audio/" + name).toURI());
        final List<Format> formats = new ArrayList<>();
        final boolean[] tracksEnded = {false};

        ExtractorOutput output = new ExtractorOutput() {
            @Override
            public TrackOutput track(int id, int type) {
                return new TrackOutput() {
                    @Override
                    public void format(Format format) {
                        if (type == C.TRACK_TYPE_AUDIO) {
                            formats.add(format);
                        }
                    }

                    @Override
                    public int sampleData(ExtractorInput input, int length, boolean allowEndOfInput) throws IOException, InterruptedException {
                        return input.skip(length);
                    }

                    @Override
                    public void sampleData(ParsableByteArray data, int length) {
                        data.skipBytes(length);
                    }

                    @Override
                    public void sampleMetadata(long timeUs, int flags, int size, int offset, CryptoData cryptoData) {
                    }
                };
            }

            @Override
            public void endTracks() {
                tracksEnded[0] = true;
            }

            @Override
            public void seekMap(SeekMap seekMap) {
            }
        };

        FileDataSource dataSource = new FileDataSource();
        long length = dataSource.open(new DataSpec(Uri.fromFile(file)));
        ExtractorInput input = new DefaultExtractorInput(dataSource, 0, length);
        MatroskaExtractor extractor = new MatroskaExtractor();
        extractor.init(output);
        PositionHolder position = new PositionHolder();

        while (!tracksEnded[0] && extractor.read(input, position) != Extractor.RESULT_END_OF_INPUT) {
            // read on until the tracks are announced
        }

        dataSource.close();
        return formats;
    }
}
