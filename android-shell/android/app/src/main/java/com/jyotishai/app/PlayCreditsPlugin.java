package com.jyotishai.app;

import android.net.Uri;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import com.android.billingclient.api.*;
import com.getcapacitor.JSArray;
import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

/** Google Play UI only. The server verifies, grants and consumes every purchase. */
@CapacitorPlugin(name = "PlayCredits")
public class PlayCreditsPlugin extends Plugin implements PurchasesUpdatedListener {
    private static final int OK = BillingClient.BillingResponseCode.OK;
    private final Handler ui = new Handler(Looper.getMainLooper());
    private final List<PluginCall> waiting = new ArrayList<>();
    private BillingClient client;
    private PluginCall checkout;

    private boolean trusted() {
        String url = getBridge().getWebView().getUrl();
        if (url == null) return false;
        Uri uri = Uri.parse(url);
        return "https".equals(uri.getScheme()) && "jyotish-ai-kr02.onrender.com".equals(uri.getAuthority());
    }

    @SuppressWarnings("deprecation")
    private boolean installedFromPlay() {
        try {
            String pkg = getContext().getPackageName();
            if (!"com.jyotishai.chat".equals(pkg)) return false;
            String installer = Build.VERSION.SDK_INT >= 30
                ? getContext().getPackageManager().getInstallSourceInfo(pkg).getInstallingPackageName()
                : getContext().getPackageManager().getInstallerPackageName(pkg);
            return "com.android.vending".equals(installer);
        } catch (Exception ignored) {
            return false;
        }
    }

    @PluginMethod public void products(PluginCall call) { connect(call); }
    @PluginMethod public void buy(PluginCall call) { connect(call); }
    @PluginMethod public void restore(PluginCall call) { connect(call); }

    private void connect(PluginCall call) {
        ui.post(() -> {
            if (!trusted() || !installedFromPlay()) {
                call.reject("Google Play unavailable.", "UNAVAILABLE");
                return;
            }
            if (client == null) {
                client = BillingClient.newBuilder(getContext())
                    .setListener(this)
                    .enableAutoServiceReconnection()
                    .enablePendingPurchases(PendingPurchasesParams.newBuilder().enableOneTimeProducts().build())
                    .build();
            }
            if (client.isReady()) {
                run(call);
                return;
            }
            waiting.add(call);
            if (waiting.size() > 1) return;
            client.startConnection(new BillingClientStateListener() {
                @Override public void onBillingSetupFinished(BillingResult result) {
                    ui.post(() -> {
                        List<PluginCall> queue = new ArrayList<>(waiting);
                        waiting.clear();
                        for (PluginCall item : queue) {
                            if (result.getResponseCode() == OK && client != null && trusted()) run(item);
                            else item.reject("Google Play unavailable.", "UNAVAILABLE");
                        }
                    });
                }
                @Override public void onBillingServiceDisconnected() {
                    // Subsequent calls use BillingClient's automatic reconnection.
                }
            });
        });
    }

    private void run(PluginCall call) {
        if ("restore".equals(call.getMethodName())) {
            client.queryPurchasesAsync(QueryPurchasesParams.newBuilder()
                .setProductType(BillingClient.ProductType.INAPP).build(), (result, list) ->
                    ui.post(() -> purchases(call, result, list)));
            return;
        }
        boolean buy = "buy".equals(call.getMethodName());
        if (buy && checkout != null) {
            call.reject("A checkout is already open.");
            return;
        }
        JSArray ids = new JSArray();
        if (buy) ids.put(call.getString("sku", ""));
        else ids = call.getArray("skus", ids);
        List<QueryProductDetailsParams.Product> items = new ArrayList<>();
        for (int i = 0; i < Math.min(ids.length(), 8); i++) {
            String sku = ids.optString(i);
            if (sku.matches("jyotish_[a-z0-9_]{2,60}")) {
                items.add(QueryProductDetailsParams.Product.newBuilder()
                    .setProductId(sku).setProductType(BillingClient.ProductType.INAPP).build());
            }
        }
        if (items.isEmpty()) {
            call.reject("No credit packs available.");
            return;
        }
        if (buy) checkout = call;
        client.queryProductDetailsAsync(QueryProductDetailsParams.newBuilder().setProductList(items).build(),
            (result, data) -> ui.post(() -> {
                if (client == null || !trusted() || result.getResponseCode() != OK) {
                    fail(call);
                    return;
                }
                JSArray products = new JSArray();
                for (ProductDetails item : data.getProductDetailsList()) {
                    List<ProductDetails.OneTimePurchaseOfferDetails> offers = item.getOneTimePurchaseOfferDetailsList();
                    if (offers == null || offers.size() != 1) continue;
                    ProductDetails.OneTimePurchaseOfferDetails offer = offers.get(0);
                    if (!"INR".equals(offer.getPriceCurrencyCode())) continue;
                    if (buy) {
                        if (checkout == call && item.getProductId().equals(call.getString("sku"))
                                && offer.getPriceAmountMicros() == call.getInt("paise", -1) * 10000L) {
                            launch(call, item, offer);
                            return;
                        }
                        continue;
                    }
                    JSObject row = new JSObject();
                    row.put("sku", item.getProductId());
                    row.put("micros", offer.getPriceAmountMicros());
                    row.put("price", offer.getFormattedPrice());
                    products.put(row);
                }
                if (buy) fail(call);
                else call.resolve(new JSObject().put("products", products));
            }));
    }

    private void launch(PluginCall call, ProductDetails item, ProductDetails.OneTimePurchaseOfferDetails offer) {
        String account = call.getString("account", "");
        String intent = call.getString("intent", "");
        if (!account.matches("[a-f0-9]{64}") || !intent.matches("[a-f0-9]{48}")) {
            fail(call);
            return;
        }
        BillingFlowParams.ProductDetailsParams.Builder pack = BillingFlowParams.ProductDetailsParams
            .newBuilder().setProductDetails(item);
        if (offer.getOfferToken() != null) pack.setOfferToken(offer.getOfferToken());
        BillingFlowParams params = BillingFlowParams.newBuilder()
            .setProductDetailsParamsList(Collections.singletonList(pack.build()))
            .setObfuscatedAccountId(account).setObfuscatedProfileId(intent).build();
        BillingResult result = client.launchBillingFlow(getActivity(), params);
        if (result.getResponseCode() != OK) fail(call);
    }

    private void fail(PluginCall call) {
        if (call == checkout) checkout = null;
        call.reject("Could not open this credit pack. Refresh and try again.", "UNAVAILABLE");
    }

    @Override public void onPurchasesUpdated(BillingResult result, List<Purchase> list) {
        ui.post(() -> {
            if (checkout != null) purchases(checkout, result, list);
            else if (client != null && trusted()) {
                getBridge().triggerWindowJSEvent("jyotishPlayUpdate");
            }
        });
    }

    private void purchases(PluginCall call, BillingResult result, List<Purchase> list) {
        if (checkout == call) checkout = null;
        if (client == null || !trusted()) {
            fail(call);
            return;
        }
        if (result.getResponseCode() == BillingClient.BillingResponseCode.USER_CANCELED) {
            call.resolve(new JSObject().put("cancelled", true));
            return;
        }
        if (result.getResponseCode() != OK || list == null) {
            fail(call);
            return;
        }
        JSArray proofs = new JSArray();
        for (Purchase purchase : list) {
            AccountIdentifiers ids = purchase.getAccountIdentifiers();
            if (ids == null || !call.getString("account", "").equals(ids.getObfuscatedAccountId())) continue;
            if (ids.getObfuscatedProfileId() == null || !ids.getObfuscatedProfileId().matches("[a-f0-9]{48}")) continue;
            JSObject proof = new JSObject();
            proof.put("intent", ids.getObfuscatedProfileId());
            proof.put("token", purchase.getPurchaseToken());
            proofs.put(proof);
        }
        call.resolve(new JSObject().put("purchases", proofs));
    }

    @Override protected void handleOnDestroy() {
        ui.post(() -> {
            waiting.clear();
            checkout = null;
            if (client != null) client.endConnection();
            client = null;
        });
    }
}
