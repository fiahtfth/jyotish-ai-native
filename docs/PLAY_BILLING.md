# Jyotish AI billing

The Google Play Capacitor package is com.jyotishai.chat. Use android-shell/scripts/build-play.sh to produce the Play update. The separate com.jyotishai.app build cannot initiate Play checkout. Its frontend and FastAPI backend are served together. The separate Flutter project is unchanged. Deploying the server alone cannot add native checkout to an older Android build.

## Rollout with sales disabled

1. Back up the database, install backend requirements and build the frontend. App startup migrates to Alembic 0028. Existing permanent credits remain gifts. Daily allowances, prior balances, coupons and chat history survive. Avoid downgrading this migration after orders exist.
2. Leave `JYOTISH_PLAY_MODE=off`. Do not use `JYOTISH_DEV_INSECURE_JWT` outside development.
3. Verify the owner’s registered email and assign a billing-only grant in the secret environment variable JYOTISH_BILLING_OWNERS. Its JSON object maps the lowercase address to an object with the integer user_id, the original account creation timestamp in registered (UTC, Python datetime.isoformat without a timezone suffix), and a unique Base32 TOTP secret in secret. Use pyotp.random_base32() or a secure equivalent and enrol it privately in the owner's authenticator. Keep keys out of logs and source control. This role is independent of JYOTISH_ADMIN_EMAILS, which controls general administration and quality reports. Deleting and re-registering an account requires a new grant.
4. Sign in, open **Account settings → Credits and coupons → Billing dashboard** or visit `/admin/billing`. Unlock with the current authenticator code. Sessions lock after ten minutes. In production the previous direct gift API is disabled. Use **Accounts** to look up an exact email, review the ledger, adjust gift credits or pause purchases. Record a reason without personal details. Use **Coupons** to create or disable a campaign. Copy new codes before leaving the page.
5. **Pricing** previews your changes. A test version applies only to verified accounts on the server test list. Other customers keep their last non-test rates, with checkout disabled. When ending the test, load the original prices before applying an off version since off and live rates affect all users. The existing default is 50 daily credits and 10 per ordinary reading. Version zero preserves existing rates. The suggested schedule charges 20 for a repeat palm scan or explicit detailed numerology report and 30 for a combined reading or palm compatibility. The first scan per profile and basic lookups stay free. Credit packs do not expire or convert back to cash. Changes to the daily grant take effect on the next grant. Welcome credits are for new registrations only.
6. Load an older version as a draft to roll pricing back. Review the settings, enter a reason and publish. Loading a draft always defaults to checkout off. The dashboard verifies the Play catalogue. Changes to prices shown by Google Play are made separately in Play Console.

## Indian one-time products

Set up the merchant profile and one active buy option per product in India. Use a single quantity, INR and no other offers. At 50 paise per credit the proposed catalogue is as follows.

| Play ID | Pack | Base | Bonus | Price |
|---|---|---:|---:|---:|
| jyotish_100 | Starter | 100 | 0 | ₹50 |
| jyotish_200 | Popular | 200 | 20 | ₹100 |
| jyotish_500 | Value | 500 | 100 | ₹250 |
| jyotish_1000 | Premium | 1000 | 300 | ₹500 |

Use a dedicated Google Play Android Developer API service account with app-level access to view products, financial and order information, verify and consume purchases, and read voided purchases. Mount its JSON as a private file and set `JYOTISH_PLAY_CREDENTIALS_FILE` to that absolute path. Use a new independent Fernet key in `JYOTISH_PLAY_ENCRYPTION_KEY` for pending tokens. Generate one securely with Python's `cryptography.fernet.Fernet.generate_key()`. Back it up before taking payments and keep it stable through deploys. Verification uses the service account only.

## Closed testing

- Use the same email list for the closed track and [Play licence testing](https://support.google.com/googleplay/android-developer/answer/6062777). Save it in both places before opening checkout. Set `JYOTISH_PLAY_TESTERS` privately on Render to those exact comma-separated addresses and `JYOTISH_PLAY_MODE=test`. Publish a test policy in the dashboard. Only verified Jyotish accounts on the list can open test checkout.
- Each tester should install from Google Play with the listed account and sign in to Jyotish with the same email. Check the account and test notice on Google's purchase sheet. [Google can bill the account that downloaded the app](https://developer.android.com/google/play/billing/test/setup). Use only a test card and cancel if the account is different, the test notice is absent or a real payment method appears.
- Confirm that the signed bundle uses an unused version code higher than the Play Console release. Upload to the test track, install from Google Play, and use an Indian Play profile. Web, other stores and sideloaded APKs cannot open this checkout.
- In the dashboard check the prices and select the test mode. Type `ENABLE TEST` to apply this version. Only select a Play **test card**. Cancel the purchase if a real payment method appears. Test credits are isolated, excluded from sales and available only to authorised test accounts in the test environment.
- Check approval, decline, cancellation, pending approval, force-close and reopen, repeat purchase, account switching and refund. After a successful order check both the wallet and Play Console. Verify that a refund reverses credits once and that an already-spent balance is flagged for review. A mismatched or unexpected real charge in test mode needs immediate investigation in Play Console.
- Schedule `python -m scripts.reconcile_play` from the backend directory in an independent job with the same production database and payment settings every five minutes. Alert on any nonzero exit. The Render free web service may sleep. The **Orders** page can also trigger a manual sync. The job polls Google for voided purchases and retries pending and unconsumed orders. Retain credentials and continue the job when stopping new orders.
- Confirm the privacy, support and store disclosures, actual settlement, refunds, quotas, staff access and schedules before a separate live decision. Set the server mode to `live` only after approval. The owner must also select live and type `ENABLE LIVE`. To halt sales select off, then apply, or set server mode to off. Existing receipts can still be verified.

## Records and reconciliation

The backend snapshots the pack price and quantity at checkout. Google supplies the order and transaction state. A payment can grant credits only once. A verified grant commits before consumption so a lost response can be recovered without duplicating credits. The checkout sheet rechecks unfinished purchases on foreground and on demand.

Cash refunds are handled in Google Play Console. A synced reversal removes the refunded purchase and bonus from the purchased balance, leaving daily and gift credits untouched. Investigate shortfalls in **Orders** before resuming the affected account. Export CSV amounts are in paise. The dashboard's model and hosting cost estimates use the rates you enter. Missing token counts, taxes and settlement changes can affect the figures. Use Play financial reports for the final numbers.

Review [Google Play purchase security](https://developer.android.com/google/play/billing/security) and [one-time product lifecycle](https://developer.android.com/google/play/billing/lifecycle/one-time) before rollout.
