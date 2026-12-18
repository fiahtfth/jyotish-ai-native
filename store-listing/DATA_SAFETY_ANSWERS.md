# Data Safety Form — exact answers (Google Play style; PhonePe asks similar)
Based on what the backend ACTUALLY does — verified against the codebase.
Answer honestly; these are all defensible because the app was built this way.

## Headline answers (the ones reviewers check first)
- Does your app collect or share user data? **YES — collects, does NOT share/sell**
- Is data encrypted in transit? **YES** (HTTPS-only; cleartext disabled in the app)
- Can users request data deletion? **YES — and stronger: full self-service
  account deletion inside the app** (menu → delete account; wipes profiles,
  chats, wallet and personal credit history. See the limited payment records below.)

## Data types — what to declare

### Personal info
| Data | Collected? | Shared? | Purpose | Required or optional |
|---|---|---|---|---|
| Email address | YES | NO | Account creation, sign-in | Required |
| Name / display name | YES (user-entered, any text) | NO | Personalization | Optional-ish (asked at birth-details step) |

### Google Play purchases
- Before enabling checkout, update the Play declaration for purchase history used for app functionality, account management, fraud prevention and payment support. Review the current form and disclosures for the included Billing SDK.
- Google processes payment details. The backend checks order identifiers, product, amounts, region, token, opaque account and checkout identifiers, and transaction status. It does not receive card numbers or bank credentials.
- After account deletion, limited order records, token hashes, aggregate usage and audit records remain. Never put sensitive data in operator notes.
- Use the Google Play build exclusively for Play purchases. The web app and other installations have no external payment link.

### Sensitive personal info
| Data | Collected? | Shared? | Purpose |
|---|---|---|---|
| **Date of birth** | YES | NO | Core functionality — chart computation |
| **Time of birth** | YES | NO | Core functionality |
| **Place of birth** (city-level, user-typed — NOT device GPS) | YES | NO | Core functionality |

IMPORTANT distinctions for the form:
- This is user-entered birth information, NOT the device's precise location —
  do NOT tick "precise location". If there's a "user-entered personal info"
  or approximate/self-reported category, use it.
- Device location: the Android app declares no location permission and never
  reads device location, so "Location: not collected" is the correct answer
  for the store build. (The website's Prashna page has an optional "Use my
  current location" button; it is hidden inside the Android app.)
- Birth data of FAMILY MEMBERS can optionally be added (multiple profiles) —
  if the form asks "data about others", that's the honest yes.

### App activity / messages
| Data | Collected? | Shared? | Purpose |
|---|---|---|---|
| Chat messages with the AI astrologer | YES (stored server-side) | See AI note below | Core functionality |
| Self-reported outcomes ("did this happen") | YES | NO | Product improvement / accuracy tracking |

### App info & performance / Device IDs
- Crash logs: NO crashlytics integrated — answer NO unless you add it
- Device identifiers: NO — the app does not read device IDs
- Advertising: NO ads, NO advertising ID — declare "no ads"

## THE CRITICAL DISCLOSURE — third-party AI processing
Chat content and birth-chart facts ARE sent to third-party LLM providers
(currently Google Gemini; fallbacks Groq/OpenRouter) to generate answers.
How to answer honestly:
- "Is data shared with third parties?" → YES, for this item: data transferred
  to AI service providers **as processors, for the sole purpose of generating
  the answer** — this is "sharing" in the strictest reading of the form.
- In the purposes column: app functionality only. No advertising, no analytics,
  no sale.
- The app ALSO has a mitigating feature worth mentioning in any free-text
  box: users can withdraw AI-processing consent in-app (account menu),
  after which no external AI calls are made for them.
- Google Gemini API terms: data not used for training (paid tier/API);
  verify your API plan's data terms and keep it consistent.

## Data retention free-text (if asked)
"Account data is kept until the user deletes their account, which removes
birth profiles, conversations and the wallet. Limited order records and
replay-prevention hashes are retained without the account link for reconciliation."

## Why this passes review
Everything above matches actual app behavior:
- encryption in transit: yes, HTTPS enforced
- deletion: real self-service, verified
- no third-party sharing except AI processors: true by architecture
- no ads, no trackers, no device IDs: true
