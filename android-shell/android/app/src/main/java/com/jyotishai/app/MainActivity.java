package com.jyotishai.app;

import android.os.Bundle;
import android.webkit.WebView;
import androidx.activity.OnBackPressedCallback;
import com.getcapacitor.BridgeActivity;

public class MainActivity extends BridgeActivity {

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        registerPlugin(PlayCreditsPlugin.class);
        super.onCreate(savedInstanceState);
        if (getBridge() == null) {
            return;
        }
        // The live site can take up to a minute to answer after the server has
        // been idle. Show the bundled status page first; it forwards to the site.
        String statusUrl = getBridge().getErrorUrl();
        if (statusUrl != null) {
            getBridge().getWebView().loadUrl(statusUrl);
        }
        // Back moves through the site's pages, and leaves the app from the first one.
        getOnBackPressedDispatcher().addCallback(this, new OnBackPressedCallback(true) {
            @Override
            public void handleOnBackPressed() {
                WebView webView = getBridge().getWebView();
                if (webView.canGoBack()) {
                    webView.goBack();
                } else {
                    moveTaskToBack(true);
                }
            }
        });
    }
}
