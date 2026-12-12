# Chat consultation services

The chat page is the entry point. The backend checks the active profile and runs the safety check before routing service requests in [services.py](../backend/app/chat/services.py). Requests that do not match a service continue through the ordinary consultation. The service router uses phrases in English, Hindi and Hinglish. It calls the existing calculation engines directly.

| Try in chat | Expected result |
| --- | --- |
| Show my D9 chart | An inline chart, or an explanation if a birth time is unavailable |
| मेरी कुंडली दिखाओ | An inline birth chart |
| Match my kundli with Asha | Uses a permitted saved adult profile if available. Otherwise asks about consent before requesting birth details |
| Kundli milan | Starts a one-time comparison. Respond to each question separately |
| Car muhurat in Jaipur next month | Up to three upcoming windows in local time |
| जयपुर का पंचांग 20 जनवरी 2027 | Day-specific Panchang in Jaipur |
| Prashna in Jaipur | Asks for the question, then uses the local time at calculation |
| Annual reading for 2027 | A solar return chart and a brief interpretation |
| Family profiles | Offers saved conversations. Adding a new person starts the guided birth questions inside chat |
| Download my kundli PDF | A download button bound to the active profile. The report is in English |

Ask “why?” immediately after matching or a muhurta for a score breakdown or an explanation of the first window. Send “cancel” during setup to end the flow.

## Getting started

New accounts go directly to chat. The [birth conversation](../frontend/src/components/BirthConversation.tsx) asks one question at a time and uses the account name if available. Family setup asks for permission before collecting personal details. Users can tap a previous answer to revise it. City searches go to the place lookup service. The completed profile is submitted for calculation only after confirmation. Partial answers stay in page memory and are discarded on reload or cancellation. The detailed form remains available for manual coordinates and editing an existing profile.

The composer accepts text only. No microphone permission is needed.

## State and billing

- Both chat endpoints use the same handler. Setup questions, profile actions, PDF links and the immediate matching or muhurta explanation do not deduct credits. Completed calculations use the normal question price. The balance check still applies before starting a reading. Clarification-only responses, conversational acknowledgements, memory recall, private safety replies and generation failures do not incur a debit. Local safety replies remain available at zero balance.
- The composer assigns a random turn ID per send. Both endpoints recognise retries with the same ID in the same conversation while its history exists. Completed messages and any debit commit together. A new send with the same words is a new request. The app never automatically resends a broken stream.
- The greeting and account settings use the server’s reading price and show the daily refresh in the device’s local time.
- The last assistant message carries pending state scoped to the conversation and chart fingerprint. The browser never supplies this state. Changing the active profile opens its separate conversation.
- For one-time matching, enter personal details only in response to matching prompts. The entered date and time are held in a bounded, process-local draft with a 15-minute expiry. Expired entries are purged on draft access. A restart or a different worker can require re-entry. The match result remains in chat. A one-time comparison does not create a family profile.
- The PDF endpoint checks the expected profile ID when provided. Unknown birth times produce a limited report with Moon possibilities.

Regression checks live in [backend tests](../backend/tests/test_chat_services.py) and the [mobile browser flow](../frontend/e2e/app.spec.ts).

## Admin gifts

In Account settings, choose **Gift credits**. Enter the recipient’s registered email and 1–10,000 whole credits. Review the returned account name, email and amount, then confirm. The receipt number identifies the gift in the credit ledger. If the connection drops, use **Retry same gift** in the same screen. Starting a new gift creates a new grant.

Only accounts approved by the existing `JYOTISH_ADMIN_EMAILS` configuration can access this feature. When email delivery is configured, the admin must have verified their email. The recipient must be a different registered account. A family profile shares its owner’s balance.

Gift credits use the non-expiring balance. Daily credits are spent first. The sender’s balance stays unchanged. Migration `0021` adds a unique gift reference to prevent duplicate credits on retry.

## Single-use coupons

A signed-in user can open **Account settings → Redeem coupon**, enter a gift code, and select **Redeem credits**. The first successful redemption adds the server-defined amount to that account’s non-expiring balance. Retrying on the same account confirms the receipt without adding credits again. Deleting the account does not release a spent code.

Migration `0022` provisions one 100-credit coupon by its digest. Keep the original code private until sharing it with the intended recipient. The code is a bearer secret and does not require the recipient to be an admin. The app has no public coupon creation endpoint.
