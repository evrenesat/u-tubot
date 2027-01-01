package com.liskovsoft.smartyoutubetv2.tv.utubot;

import android.annotation.SuppressLint;
import android.content.Intent;
import android.content.pm.PackageInfo;
import android.os.Build;
import android.os.Bundle;
import android.view.ViewGroup;
import android.webkit.RenderProcessGoneDetail;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

import androidx.annotation.RequiresApi;

import com.liskovsoft.sharedutils.helpers.MessageHelpers;
import com.liskovsoft.smartyoutubetv2.common.R;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotBriefingPage;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotClient;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotPlayerLog;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotSettings;
import com.liskovsoft.smartyoutubetv2.tv.ui.common.LeanbackActivity;

import java.io.IOException;

/**
 * Shows a briefing: the backend's template in a WebView that fills the screen. A briefing id given by the intent
 * (`EXTRA_BRIEFING_ID`) asks the paired TV's view token first and loads the briefing by id with that token; without an id
 * the screen opens the embedded fixture (the debug harness). The page takes the remote's Left, Right and OK; Back leaves
 * the briefing and returns to the screen it was opened from. Only the backend's own address loads here, and a renderer
 * that dies closes the screen, not the app.
 */
public class UtubotBriefingActivity extends LeanbackActivity {
    private static final int BRIEFING_VIEW_TIMEOUT_MS = 15_000;
    private WebView mWebView;
    private int mLoadGeneration;

    @SuppressLint("SetJavaScriptEnabled")
    @Override
    public void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        showBriefing(getIntent());
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        showBriefing(intent);
    }

    private void showBriefing(Intent intent) {
        int generation = ++mLoadGeneration;
        destroyWebView();

        UtubotSettings utubotSettings = UtubotSettings.instance(this);
        String baseUrl = utubotSettings.getUrl();
        String briefingId = intent != null && intent.hasExtra(UtubotBriefingPage.EXTRA_BRIEFING_ID)
                ? intent.getStringExtra(UtubotBriefingPage.EXTRA_BRIEFING_ID) : null;
        String demoUrl = null;

        if (briefingId == null) {
            demoUrl = UtubotBriefingPage.demoUrl(baseUrl);

            if (demoUrl == null) {
                MessageHelpers.showLongMessage(this, R.string.utubot_briefing_unavailable);
                finishReally();
                return;
            }
        } else if (!UtubotBriefingPage.isBriefingId(briefingId)) {
            MessageHelpers.showLongMessage(this, R.string.utubot_briefing_unavailable);
            finishReally();
            return;
        }

        WebView webView;

        try {
            webView = new WebView(this);
        } catch (Exception e) {
            // No WebView on this TV (its provider is missing or disabled)
            MessageHelpers.showLongMessage(this, R.string.utubot_briefing_unavailable);
            finishReally();
            return;
        }

        mWebView = webView;
        logWebViewPackage();

        webView.setBackgroundColor(0xFF000000);

        WebSettings settings = webView.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        settings.setUseWideViewPort(true);
        settings.setLoadWithOverviewMode(true);

        webView.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                return !UtubotBriefingPage.isOwnOrigin(baseUrl, request.getUrl().toString());
            }

            @RequiresApi(api = Build.VERSION_CODES.O)
            @Override
            public boolean onRenderProcessGone(WebView view, RenderProcessGoneDetail detail) {
                onWebViewGone(view);
                return true;
            }
        });

        setContentView(webView, new ViewGroup.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        webView.requestFocus();

        if (demoUrl != null) {
            webView.loadUrl(demoUrl);
        } else {
            loadBriefing(baseUrl, briefingId, utubotSettings.getToken(), generation);
        }
    }

    private void loadBriefing(String baseUrl, String briefingId, String token, int generation) {
        Thread thread = new Thread(() -> {
            String url = null;

            try {
                UtubotClient.BriefingView view = new UtubotClient(baseUrl, token).quiet()
                        .briefingView(briefingId, BRIEFING_VIEW_TIMEOUT_MS);
                url = UtubotBriefingPage.viewUrl(baseUrl, briefingId, view.token);
            } catch (IOException | RuntimeException e) {
                UtubotPlayerLog.event("briefing view", "failed");
            }

            final String target = url;

            runOnUiThread(() -> {
                if (generation != mLoadGeneration || mWebView == null || isFinishing() || isDestroyed()) {
                    return;
                }

                if (target == null) {
                    MessageHelpers.showLongMessage(this, R.string.utubot_briefing_unavailable);
                    finishReally();
                    return;
                }

                mWebView.loadUrl(target);
            });
        }, "utubot-briefing-view");
        thread.setDaemon(true);
        thread.start();
    }

    @Override
    public void onBackPressed() {
        finishReally();
    }

    @Override
    public void finishReally() {
        super.finishReally();
        destroyWebView();
    }

    @Override
    public void onDestroy() {
        destroyWebView();
        super.onDestroy();
    }

    private void destroyWebView() {
        WebView webView = mWebView;

        if (webView == null) {
            return;
        }

        mWebView = null;

        if (webView.getParent() instanceof ViewGroup) {
            ((ViewGroup) webView.getParent()).removeView(webView);
        }

        webView.destroy();
    }

    private void logWebViewPackage() {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) {
            return;
        }

        PackageInfo webView = WebView.getCurrentWebViewPackage();
        UtubotPlayerLog.event("briefing webview", webView != null ? webView.packageName + " " + webView.versionName : "none");
    }

    private void onWebViewGone(WebView webView) {
        if (webView == mWebView) {
            destroyWebView();
        } else {
            if (webView.getParent() instanceof ViewGroup) {
                ((ViewGroup) webView.getParent()).removeView(webView);
            }

            webView.destroy();
        }

        MessageHelpers.showLongMessage(this, R.string.utubot_briefing_unavailable);
        finishReally();
    }
}
