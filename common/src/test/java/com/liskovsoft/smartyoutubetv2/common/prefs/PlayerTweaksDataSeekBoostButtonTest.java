package com.liskovsoft.smartyoutubetv2.common.prefs;

import org.junit.Test;

import java.lang.reflect.Field;
import java.lang.reflect.Modifier;
import java.util.HashMap;
import java.util.Map;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

/**
 * The fast seek button is one row of the player buttons: its own bit, on by default, and no bit is used twice.
 * The settings list itself is checked by the settings index ({@code SettingsIndexAssetTest}).
 */
public class PlayerTweaksDataSeekBoostButtonTest {
    @Test
    public void theSettingsListOffersTheButton() throws Exception {
        Map<String, Integer> bits = buttonBits();

        Integer boost = bits.get("PLAYER_BUTTON_SEEK_BOOST");

        assertTrue("the fast seek button has no bit", boost != null);
        assertEquals(Integer.valueOf(1 << 29), boost);
        assertFalse("the fast seek button takes the bit of the old format", boost == 1 << 30);
        assertTrue("the fast seek button is on by default",
                (PlayerTweaksData.PLAYER_BUTTON_DEFAULT & boost) == boost);

        Map<Integer, String> owners = new HashMap<>();

        for (Map.Entry<String, Integer> entry : bits.entrySet()) {
            String other = owners.put(entry.getValue(), entry.getKey());

            assertTrue(entry.getKey() + " shares its bit with " + other, other == null);
        }
    }

    private static Map<String, Integer> buttonBits() throws Exception {
        Map<String, Integer> bits = new HashMap<>();

        for (Field field : PlayerTweaksData.class.getDeclaredFields()) {
            if (field.getName().startsWith("PLAYER_BUTTON_") && Modifier.isStatic(field.getModifiers())
                    && field.getType() == int.class && !field.getName().equals("PLAYER_BUTTON_DEFAULT")) {
                bits.put(field.getName(), field.getInt(null));
            }
        }

        return bits;
    }
}