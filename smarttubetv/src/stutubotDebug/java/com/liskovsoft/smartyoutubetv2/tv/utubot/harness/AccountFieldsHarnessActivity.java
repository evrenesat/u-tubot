package com.liskovsoft.smartyoutubetv2.tv.utubot.harness;

import android.app.Activity;
import android.os.Bundle;
import android.util.Log;

import com.liskovsoft.googlecommon.common.models.V2.TextItem;
import com.liskovsoft.googlecommon.common.models.auth.info.AccountInt;
import com.liskovsoft.googlecommon.service.oauth.YouTubeAccount;
import com.liskovsoft.mediaserviceinterfaces.oauth.Account;
import com.liskovsoft.sharedutils.helpers.Helpers;

import java.lang.reflect.Field;

public class AccountFieldsHarnessActivity extends Activity {
    private static final String TAG = "UtubotAccountProof";

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        try {
            AccountInt ai = accountInt("Ada", "ada@example.com", true, true);
            YouTubeAccount live = YouTubeAccount.from(ai);
            log("live", live);

            Account specEmail = YouTubeAccount.from(Helpers.mergeData(7, "Ada", null, true, "refresh-token", "ada@example.com", true, null, "Ada"));
            log("specEmail", specEmail);

            Account specNoEmail = YouTubeAccount.from(Helpers.mergeData(7, "Ada", null, true, "refresh-token", null, true, null, "Ada"));
            log("specNoEmail", specNoEmail);

            Account specId0NoEmail = YouTubeAccount.from(Helpers.mergeData(0, "Ada", null, true, "refresh-token", null, true, null, "Ada"));
            log("specId0NoEmail", specId0NoEmail);

            YouTubeAccount anonymous = YouTubeAccount.from(Helpers.mergeData(0, null, null, false, "refresh-token", null, false, null, null));
            log("anonymous", anonymous);

            Account specTokenOnly = YouTubeAccount.fromToken("refresh-token");
            log("tokenOnly", specTokenOnly);
        } catch (Exception e) {
            Log.e(TAG, "error: " + e, e);
        }
        finish();
    }

    private static AccountInt accountInt(String name, String email, boolean selected, boolean hasChannel) throws Exception {
        AccountInt ai = new AccountInt();
        Field fn = AccountInt.class.getDeclaredField("mName");
        fn.setAccessible(true);
        fn.set(ai, text(name));
        Field fe = AccountInt.class.getDeclaredField("mEmail");
        fe.setAccessible(true);
        fe.set(ai, text(email));
        Field fs = AccountInt.class.getDeclaredField("mIsSelected");
        fs.setAccessible(true);
        fs.setBoolean(ai, selected);
        Field fc = AccountInt.class.getDeclaredField("mHasChannel");
        fc.setAccessible(true);
        fc.setBoolean(ai, hasChannel);
        return ai;
    }

    private static TextItem text(String value) throws Exception {
        TextItem item = new TextItem();
        Field f = TextItem.class.getDeclaredField("mFullText");
        f.setAccessible(true);
        f.set(item, value);
        return item;
    }

    private static void log(String label, Account account) {
        if (account == null) {
            Log.i(TAG, label + ": null");
            return;
        }
        Log.i(TAG, label + ": id=" + account.getId() + " email=" + account.getEmail()
                + " name=" + account.getName() + " isEmpty=" + account.isEmpty()
                + " profile=" + account.getProfileName());
    }
}
