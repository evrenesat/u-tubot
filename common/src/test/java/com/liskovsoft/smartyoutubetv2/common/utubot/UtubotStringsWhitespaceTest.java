package com.liskovsoft.smartyoutubetv2.common.utubot;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;

import java.io.File;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.ArrayList;
import java.util.List;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

import static org.junit.Assert.assertTrue;

/**
 * Android trims leading and trailing whitespace of an unquoted string resource. Cut labels that add a suffix with a leading
 * space must keep it, so those values are wrapped in double quotes (UTB-521).
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotStringsWhitespaceTest {
    private static final String STRINGS = "src/main/res/values/utubot_strings.xml";
    private static final Pattern STRING = Pattern.compile("<string\\s+name=\"([^\"]+)\">([^<]*)</string>");

    private static String strings() throws Exception {
        File file = new File(STRINGS);

        if (!file.exists()) {
            file = new File("common/" + STRINGS);
        }

        return new String(Files.readAllBytes(file.toPath()), StandardCharsets.UTF_8);
    }

    @Test
    public void leadingAndTrailingSpacesAreQuoted() throws Exception {
        String source = strings();
        List<String> unquoted = new ArrayList<>();
        Matcher matcher = STRING.matcher(source);

        while (matcher.find()) {
            String name = matcher.group(1);
            String value = matcher.group(2);

            if ((value.startsWith(" ") || value.endsWith(" ")) && !(value.startsWith("\"") && value.endsWith("\""))) {
                unquoted.add(name);
            }
        }

        assertTrue("strings with an edge space must be quoted: " + unquoted, unquoted.isEmpty());
    }
}
