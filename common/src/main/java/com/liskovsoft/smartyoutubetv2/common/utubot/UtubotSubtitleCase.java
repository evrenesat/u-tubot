package com.liskovsoft.smartyoutubetv2.common.utubot;

import androidx.annotation.Nullable;

import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.Deque;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Subtitles written in capitals, put into sentence case. A track is all caps when more than half of its cues with at least
 * {@link #MIN_LETTERS} letters have at least {@link #CAPS_RATIO} of their letters upper case. Only an all-caps track is converted; a
 * track that is not caps is returned as it is. Converted: the first word of each sentence and line, the pronoun I and its contractions
 * (English), the built-in proper nouns and the names learned from the track's mixed-case cues; every other word is lower case. A word
 * with a lower case letter is kept, and so are sound tags such as [MUSIC], acronyms with periods (U.S.) and lines of interjections.
 * Turkish follows its dotted and dotless i; Dutch IJ stays a digraph. The shared vectors in ai/subtitle_case_vectors.json pin this
 * file.
 */
public final class UtubotSubtitleCase {
    public static final int MIN_LETTERS = 6;
    public static final double CAPS_RATIO = 0.8;
    static final int TRACK_WINDOW = 50;
    static final int CACHE_MAX = 512;
    private static final Pattern WORD = Pattern.compile("(?:\\p{L}|\\p{N})+(?:['\u2019](?:\\p{L}|\\p{N})+)*");
    private static final Pattern TOKEN = Pattern.compile("\\[[^\\]\\n]*\\]|\\([^)\\n]*\\)|(?:\\p{Lu}\\.){2,4}|" + WORD.pattern());
    private static final Pattern ACRONYM = Pattern.compile("(?:\\p{Lu}\\.){2,4}");
    private static final Pattern SENTENCE_GAP = Pattern.compile(".*[.!?\u2026].*", Pattern.DOTALL);
    private static final Pattern JOINER_GAP = Pattern.compile("[\\s\\-\u2013\u2014\"'\u201c\u201d\u201e\u00bb\u00ab(\\[]*");
    private static final Pattern QUOTED_END = Pattern.compile(".*[.!?\u2026]\\s*[\"\u201d\u00bb']+\\s*", Pattern.DOTALL);
    private static final Pattern BLOCK_BREAK = Pattern.compile("\n[ \t]*\n");
    private static final Set<String> INTERJECTIONS = new HashSet<>(Arrays.asList("ah", "aah", "aaah", "oh", "ooh", "uh", "um", "hm",
            "hmm", "ha", "haha", "hah", "hey", "wow", "whoa", "ow", "ouch", "eh", "shh", "psst", "ok", "okay", "yeah", "yes", "no",
            "ugh", "huh", "yo"));
    private static final Set<String> TITLES = new HashSet<>(Arrays.asList("mr", "mrs", "ms", "dr", "prof"));
    private static final Set<String> SPEECH_VERBS = new HashSet<>(Arrays.asList("said", "says", "asked", "asks", "replied", "answered",
            "shouted", "whispered", "cried", "yelled", "called", "added", "muttered", "continued", "repeated", "vroeg", "zei", "riep",
            "antwoordde", "fluisterde", "sprak"));
    private static final Map<String, String> BUILT_IN = builtIn();

    private UtubotSubtitleCase() {
    }

    /** True when the text has at least {@link #MIN_LETTERS} letters and at least {@link #CAPS_RATIO} of them are upper case */
    public static boolean isAllCaps(@Nullable String text) {
        int letters = 0;
        int upper = 0;

        for (int i = 0; text != null && i < text.length(); ) {
            int cp = text.codePointAt(i);

            if (Character.isLetter(cp)) {
                letters++;
                upper += Character.isUpperCase(cp) ? 1 : 0;
            }

            i += Character.charCount(cp);
        }

        return letters >= MIN_LETTERS && upper >= Math.ceil(letters * CAPS_RATIO);
    }

    /** The case rules of a track's language: Turkish, Dutch, or the root locale for everything else */
    public static Locale locale(@Nullable String lang) {
        String code = lang == null ? "" : lang.trim().toLowerCase(Locale.ROOT);

        if (code.equals("tr") || code.equals("tur") || code.equals("turkish")) {
            return new Locale("tr");
        }

        if (code.equals("nl") || code.equals("nld") || code.equals("dut") || code.equals("dutch")) {
            return new Locale("nl");
        }

        return Locale.ROOT;
    }

    static boolean isEnglish(@Nullable String lang) {
        String code = lang == null ? "" : lang.trim().toLowerCase(Locale.ROOT);

        return code.isEmpty() || code.equals("en") || code.equals("eng") || code.equals("english");
    }

    /**
     * The cues of one whole track. The track is all caps when more than half of its cues with enough letters are, and not caps when
     * fewer than half are; a cue without enough letters follows the track. When exactly half are, the track has no verdict and each
     * cue is judged on its own. A track that is not caps comes back unchanged.
     */
    public static List<String> normalizeAll(List<String> texts, @Nullable String lang, Map<String, String> titleNames) {
        int eligible = 0;
        int caps = 0;

        for (String text : texts) {
            if (letters(text) >= MIN_LETTERS) {
                eligible++;
                caps += isAllCaps(text) ? 1 : 0;
            }
        }

        if (eligible == 0 || caps * 2 < eligible) {
            return new ArrayList<>(texts);
        }

        boolean tie = caps * 2 == eligible;
        Map<String, String> names = new HashMap<>(titleNames);
        names.putAll(learnNames(texts));
        Converter converter = new Converter(lang, names);
        List<String> out = new ArrayList<>(texts.size());

        for (String text : texts) {
            out.add(tie && !isAllCaps(text) ? text : converter.convert(text));
        }

        return out;
    }

    /** A WebVTT file whose cue texts are normalised with {@link #normalizeAll}; the header and the timings stay as they are */
    public static String normalizeVtt(String vtt, @Nullable String lang) {
        String[] blocks = BLOCK_BREAK.split(vtt, -1);
        List<String[]> parts = new ArrayList<>(blocks.length);
        List<String> texts = new ArrayList<>();

        for (String block : blocks) {
            String[] lines = block.split("\n", -1);
            parts.add(lines);

            if (timingLine(lines) >= 0) {
                texts.add(cueText(lines));
            }
        }

        List<String> done = normalizeAll(texts, lang, Collections.<String, String>emptyMap());
        StringBuilder out = new StringBuilder(vtt.length());
        int next = 0;

        for (int b = 0; b < blocks.length; b++) {
            String[] lines = parts.get(b);
            int timing = timingLine(lines);

            if (b > 0) {
                out.append("\n\n");
            }

            if (timing < 0) {
                out.append(blocks[b]);
                continue;
            }

            for (int i = 0; i <= timing; i++) {
                out.append(i > 0 ? "\n" : "").append(lines[i]);
            }

            if (timing + 1 < lines.length) {
                out.append('\n').append(done.get(next));
            }

            next++;
        }

        return out.toString();
    }

    /**
     * One embedded track read cue by cue, as the player delivers its cues in batches. The verdict is the majority over the last
     * {@link #TRACK_WINDOW} cues with enough letters; before the first such cue, a cue is converted only when it is all caps itself.
     * The names are learned from the mixed-case cues as they pass.
     */
    public static final class Track {
        private final Converter converter;
        private final Deque<Boolean> window = new ArrayDeque<>();
        private int capsInWindow;

        public Track(@Nullable String lang, Map<String, String> titleNames) {
            this.converter = new Converter(lang, new HashMap<>(titleNames));
        }

        public String apply(@Nullable String text) {
            if (text == null || text.isEmpty()) {
                return text == null ? "" : text;
            }

            boolean caps = isAllCaps(text);

            if (letters(text) >= MIN_LETTERS) {
                window.addLast(caps);
                capsInWindow += caps ? 1 : 0;

                if (window.size() > TRACK_WINDOW && window.removeFirst()) {
                    capsInWindow--;
                }
            }

            if (!caps) {
                converter.learn(text);
            }

            boolean convert = window.isEmpty() ? caps : capsInWindow * 2 > window.size();

            return convert ? converter.convert(text) : text;
        }
    }

    /** The conversion of one track's cues: its language, its names and a cache of the cues it has converted */
    private static final class Converter {
        private final Locale locale;
        private final boolean english;
        private final Map<String, String> names;
        private final Map<String, String> cache = new LinkedHashMap<String, String>(64, 0.75f, true) {
            @Override
            protected boolean removeEldestEntry(Map.Entry<String, String> eldest) {
                return size() > CACHE_MAX;
            }
        };

        Converter(@Nullable String lang, Map<String, String> names) {
            this.locale = locale(lang);
            this.english = isEnglish(lang);
            this.names = names;
        }

        void learn(String text) {
            Map<String, String> found = learnNames(Collections.singletonList(text));

            if (!found.isEmpty() && !names.keySet().containsAll(found.keySet())) {
                names.putAll(found);
                cache.clear();
            }
        }

        String convert(String text) {
            String hit = cache.get(text);

            if (hit == null) {
                hit = convertUncached(text, locale, english, names);
                cache.put(text, hit);
            }

            return hit;
        }
    }

    /** The mixed-case words of the texts that stand mid-sentence with a capital, by folded key (see {@link #fold}) */
    public static Map<String, String> learnNames(List<String> texts) {
        Map<String, String> names = new HashMap<>();

        for (String text : texts) {
            if (text == null || isAllCaps(text)) {
                continue;
            }

            Matcher matcher = WORD.matcher(text);

            while (matcher.find()) {
                String word = matcher.group();

                if (word.length() > 1 && Character.isUpperCase(word.codePointAt(0)) && !atSentenceStart(text, matcher.start())) {
                    names.put(fold(word, Locale.ROOT), word);
                }
            }
        }

        return names;
    }

    private static String convertUncached(String text, Locale locale, boolean english, Map<String, String> names) {
        if (isInterjectionsOnly(text)) {
            return text;
        }

        String[] lines = text.split("\n", -1);
        StringBuilder out = new StringBuilder(text.length());

        for (int i = 0; i < lines.length; i++) {
            out.append(i > 0 ? "\n" : "").append(convertLine(lines[i], locale, english, names));
        }

        return out.toString();
    }

    private static String convertLine(String line, Locale locale, boolean english, Map<String, String> names) {
        StringBuilder out = new StringBuilder(line.length());
        Matcher matcher = TOKEN.matcher(line);
        int at = 0;
        boolean start = true;
        boolean titled = false;

        while (matcher.find()) {
            String gap = line.substring(at, matcher.start());
            start = afterGap(start, gap);
            out.append(gap);
            at = matcher.end();
            String token = matcher.group();

            if (token.startsWith("[") || token.startsWith("(")) {
                out.append(token);
                titled = false;
                continue;
            }

            if (ACRONYM.matcher(token).matches()) {
                out.append(token);
                start = false;
                titled = false;
                continue;
            }

            String key = fold(token, Locale.ROOT);
            boolean begins = (start || titled) && !(QUOTED_END.matcher(gap).matches() && SPEECH_VERBS.contains(key));
            out.append(word(token, locale, english, names, begins));
            start = false;
            titled = TITLES.contains(key);
        }

        out.append(line.substring(at));

        return out.toString();
    }

    private static boolean afterGap(boolean start, String gap) {
        if (SENTENCE_GAP.matcher(gap).matches()) {
            return true;
        }

        return JOINER_GAP.matcher(gap).matches() ? start : false;
    }

    private static String word(String token, Locale locale, boolean english, Map<String, String> names, boolean start) {
        if (hasLower(token)) {
            return token;
        }

        String lower = token.toLowerCase(locale);
        String key = fold(token, Locale.ROOT);

        if (english && (key.equals("i") || key.startsWith("i'") || key.startsWith("i\u2019"))) {
            return "I" + lower.substring(1);
        }

        String name = names.get(key);

        if (name == null) {
            name = BUILT_IN.get(key);
        }

        if (name != null) {
            return name;
        }

        return start ? capitalise(lower, locale) : lower;
    }

    private static boolean isInterjectionsOnly(String text) {
        Matcher matcher = TOKEN.matcher(text);
        boolean any = false;

        while (matcher.find()) {
            String token = matcher.group();

            if (token.startsWith("[") || token.startsWith("(")) {
                continue;
            }

            any = true;

            if (!INTERJECTIONS.contains(token.toLowerCase(Locale.ROOT))) {
                return false;
            }
        }

        return any;
    }

    private static boolean atSentenceStart(String text, int at) {
        for (int i = at - 1; i >= 0; i--) {
            char c = text.charAt(i);

            if (c == '\n' || c == '.' || c == '!' || c == '?' || c == '\u2026') {
                return true;
            }

            if (!Character.isWhitespace(c) && "-\"'\u201c\u201e\u00bb([".indexOf(c) < 0) {
                return false;
            }
        }

        return true;
    }

    private static int timingLine(String[] lines) {
        for (int i = 0; i < lines.length; i++) {
            if (lines[i].contains("-->")) {
                return i;
            }
        }

        return -1;
    }

    private static String cueText(String[] lines) {
        int timing = timingLine(lines);

        return timing + 1 < lines.length ? String.join("\n", Arrays.copyOfRange(lines, timing + 1, lines.length)) : "";
    }

    private static boolean hasLower(String token) {
        for (int i = 0; i < token.length(); i++) {
            if (Character.isLowerCase(token.charAt(i))) {
                return true;
            }
        }

        return false;
    }

    /** The word in lower case with the Turkish dotless and dotted i folded to i: the key of the name tables */
    static String fold(String word, Locale locale) {
        return word.toLowerCase(locale).replace('\u0131', 'i').replace("i\u0307", "i").replace('\u0130', 'i');
    }

    static String capitalise(String lower, Locale locale) {
        if (lower.isEmpty()) {
            return lower;
        }

        if (locale.getLanguage().equals("nl") && lower.startsWith("ij")) {
            return "IJ" + lower.substring(2);
        }

        int len = Character.charCount(lower.codePointAt(0));

        return lower.substring(0, len).toUpperCase(locale) + lower.substring(len);
    }

    static int letters(@Nullable String text) {
        int count = 0;

        for (int i = 0; text != null && i < text.length(); ) {
            int cp = text.codePointAt(i);
            count += Character.isLetter(cp) ? 1 : 0;
            i += Character.charCount(cp);
        }

        return count;
    }

    private static Map<String, String> builtIn() {
        Map<String, String> map = new HashMap<>();
        String[] proper = {
                "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday",
                "January", "February", "March", "April", "June", "July", "August", "September", "October", "November", "December",
                "England", "Scotland", "Wales", "Ireland", "France", "Germany", "Spain", "Italy", "Portugal", "Greece", "Russia",
                "China", "Japan", "India", "Canada", "Mexico", "Brazil", "Argentina", "Australia", "Egypt", "Israel", "Iran", "Iraq",
                "Korea", "Turkey", "Netherlands", "Belgium", "Poland", "Sweden", "Norway", "Denmark", "Finland", "America", "Europe",
                "Africa", "Asia", "English", "Turkish", "Dutch", "French", "German", "Spanish", "Italian", "Russian", "Japanese",
                "Chinese", "Arabic", "Greek", "Portuguese", "Latin", "London", "Paris", "Berlin", "Rome", "Amsterdam",
                "USA", "UK", "TV", "DVD", "FBI", "CIA", "NASA", "OK", "Mr", "Mrs", "Dr"
        };

        for (String name : proper) {
            map.put(fold(name, Locale.ROOT), name);
        }

        for (String name : new String[] {"\u0130stanbul", "\u0130zmir", "Ankara", "Atat\u00fcrk", "T\u00fcrkiye"}) {
            map.put(fold(name, Locale.ROOT), name);
        }

        return Collections.unmodifiableMap(map);
    }
}
