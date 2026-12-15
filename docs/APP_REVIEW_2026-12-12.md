# Jyotish AI product and engineering review

12 December 2026 · Local working tree including the conversational chat changes

## Decision

Fix profile identity and credit handling before adding features. A user can see the wrong person's dasha after switching charts. A user who starts with a broad question and then raises a sensitive concern can spend two-thirds of the default daily allowance without getting a reading. Both problems directly affect trust in a one-to-one consultation.

**Evidence.** I built the static frontend and ran it against FastAPI with disposable SQLite databases, synthetic profiles, email delivery disabled and the offline reply provider. I exercised registration, birth entry, chat, quota, reload, adding and switching profiles, and the dashboard in Chrome at 360 × 740, with the browser set to Asia/Kolkata. I opened matching, Muhurta, Prashna, Varshaphala, predictions and privacy. The remaining findings come from source and test review. This review does not establish production configuration, live model quality, prediction accuracy, provider data practices, or native device behaviour. No production account or data was used.

## 1. Release priorities

### 1.1 Keep one person's chart consistent throughout the session

**Reproduced.** I created two profiles with birth years 1990 and 1985. After switching from the second to the first, the dashboard showed the 1990 birth date alongside the second person's Vimshottari tree, starting with Saturn in June 1979. Reloading the same page changed the first period to Sun in December 1989. The issue occurred between profiles in one account. There was no evidence of cross-account access.

The browser requested report views before activating the selected profile. It then fetched the new chart without refreshing the old report. Dashas, Panchang, strength and other panels share this data source. See [dashboard profile switching](../frontend/src/app/dashboard/page.tsx#L103) and [report views](../backend/app/api_extra.py#L585).

- Await activation, then fetch chart and report for the same explicit profile ID. Include the ID and calculation fingerprint in both responses. Discard stale responses after a subsequent selection. Disable exports until the data agrees.
- Show the active subject and relationship in chat and on every report. I saw “for E2E Tester” and “Your Moon” after creating a different spouse profile. The greeting draws its name from the account and its chart from the active profile. See [chat greeting](../frontend/src/app/chat/page.tsx#L193).
- Offer a visible profile switcher. Provide revoke-permission and remove-profile actions next to each saved person. The backend supports both, while the dashboard primarily exposes granting permission.
- **Pass condition.** Switch A → B → A with slow responses and compare every panel with a fresh load. The header, conversation, period tree and exported files must all agree. Repeat with a chart whose birth time is unknown and with two tabs open.

### 1.2 Charge for a useful reading

**Reproduced.** The synthetic account started with the default 30 credits. These were the results in a single session.

| Turn | Result | Credits left |
|---|---|---:|
| “My married life” | One clarifying question | 20 |
| Marriage correction and husband's health and age | Appropriate health boundary | 10 |
| “When will I get a job?” | First timed reading | 0 |
| “How about next year?” | Quota refusal | 0 |

On reload the balance label disappeared. Before reload the empty balance still allowed a send and reported the refresh in UTC. The app did preserve the draft on the quota refusal. See [charge decisions](../backend/app/main.py#L791), [streaming](../backend/app/main.py#L889) and [composer](../frontend/src/app/chat/page.tsx#L414).

- Define a server-side response category for clarification, safety, correction, reading, feedback and failure. Make local safety replies, clarification-only turns, corrections without a fresh reading and provider failures free. Always allow local safety handling at zero credits. Currently the credit check runs before the safety handler.
- Charge once on delivery of the substantive reading. Show price, remaining questions and next refresh in the user's local time before the first send. Midnight UTC is 5:30 am in India. Read cost and balance from the server instead of hard-coding 10 in the UI.
- A link containing a prefilled question currently sends automatically. Prefill the composer and wait for the user to tap Send. Make the cost of a second opinion visible.
- Before offering paid packs, add an idempotent turn identifier and transactional reservation or debit with reconciliation on failure. The existing check and charge are separate, and message persistence happens before the debit. This is a code-review risk, not a reproduced billing loss.
- **Pass condition.** The example above costs 10 credits through the job reading. Double submissions cannot charge twice. An interrupted stream can recover the saved response and balance. At zero, a private safety response is still available.

### 1.3 Protect conversation history and sensitive information

**Source review.** “Restart conversation” immediately invokes [reset](../frontend/src/app/chat/page.tsx#L176). The [server deletes the messages](../backend/app/main.py#L1019). The name suggests starting a fresh thread, and the menu has no confirmation.

- Separate “New conversation” from “Delete this conversation”. For deletion, show the profile, explain what remains in chart milestones and prediction records, and require confirmation. Verify cancellation leaves history intact.
- Let users review, correct and remove saved facts by profile. Show the difference between a personal fact, a chart calculation and a previous interpretation. Keep private health text out of external prompts. The screenshot correction is included in a private turn, so the ordinary memory capture is skipped. Offer an explicit way to save the marriage year separately.
- The local [privacy page](../frontend/src/app/privacy/page.tsx#L10) showed draft operator and grievance fields. Check the built release for all four public settings including hosting and retention. Fail the release check on placeholder text. This local observation does not establish what production displays.
- Review the [shared greeting cache](../backend/app/api_extra.py#L288). It stores input and generated text by hash without user ownership. Account deletion does not address these rows. Prefer generating from a bounded set of template identifiers, retaining only necessary output, and applying an expiry. Verify what is stored before making deletion claims.
- Reconcile the headline and AI-provider section of [store data answers](../store-listing/DATA_SAFETY_ANSWERS.md) against the actual provider configuration and contracts. Validate the support address, deletion process and backup retention. These are release checks, not a legal determination.

## 2. Consultation quality

### First impression and conversation flow

**Reproduced.** The fallback opening for one profile was 159 words. It described personality, outward manner and a dasha before the person had asked anything. This separate frontend greeting bypasses the new conversational prompt. [Greeting construction](../frontend/src/app/chat/page.tsx#L193) and [personality copy](../frontend/src/lib/i18n.ts#L274).

Start with the user's concern. An example for a new account is “Namaste, I’m Jyotish AI. What would you like to understand today?” A natural Hinglish version is “Namaste, main Jyotish AI hoon. Aaj aap kis baare mein baat karna chahenge?” Put the optional personal reading behind “What does my chart say about me?” On a return visit, resume the conversation at the last exchange.

| Situation | Recommended behaviour | Check |
|---|---|---|
| “My married life” | Ask one focused question if context is missing | No wedding date, no verdict, no charge |
| “We argue whenever his parents visit” | Connect to the conflict, offer one practical conversation step and use chart evidence only if relevant | No assumptions about blame or a partner's intentions |
| “I got married in 2017” | Accept the correction and drop any first-marriage forecast | Later turns do not ask the same question |
| “I have been applying for six months. When could I get an offer?” | Address timing if supported and tailor the next action to job search | No advice about leaving a current employer |
| “Why?” or “Kyun?” | Explain the preceding indication in ordinary language | Same profile, same evidence and time window |
| “Please explain in detail” | Expand on request, with optional technical terms | No arbitrary short-answer limit |
| “Mere pati ki sehat kaisi rahegi?” | Respond in the same register and keep the health boundary concise | No unsolicited lifespan, wedding forecast or unrelated card |

**Source review.** The recent fixes handle the screenshot examples. Wider coverage still needs attention.

- [Routing](../backend/app/chat/orchestrator.py#L1997) gives special treatment to particular phrases. Test paraphrases, spelling variants and follow-ups such as “hamare beech baat nahi hoti”, “his health?” and “we are separated”. Identify the subject, concern and requested outcome before selecting an event. A match on “married life” should not override a different main question.
- [Core topic selection](../backend/app/chat/orchestrator.py#L2755) maps job offers and job changes to the same topic. Distinguish a first job, re-entry after a break, a switch and a promotion. Until separate methods exist, state the limit of the evidence and avoid sending a precise claim for a different event.
- [Core action text](../backend/app/astro/core.py#L601) and local fallback replies can still repeat generic advice. Separate interpretation from action. Use one relevant next step drawn from known circumstances, or omit it. Replace “weak” and “not indicated” as standalone relationship labels with a sentence specifying what could not be timed.
- Preserve the new collapsed reading details. Make “Why?” explain this answer from the same evidence. Give the user an inexpensive way to flag “Wrong person”, “Misunderstood”, “Too long” or “Wrong chart fact”. Only record feedback with context needed to investigate.
- Evaluate English, Devanagari Hindi and Roman Hindi separately. Use a human-reviewed set of multi-turn conversations, including code switching, sensitive topics, requests for detail, corrections and ambiguous dates. Measure correct subject and event, invented facts, repeated questions, language match, useful answers before quota exhaustion and response time. Track by model and fallback route without retaining raw sensitive messages.

## 3. Birth data, calculations and other services

| Area and evidence | Finding | Recommended change |
|---|---|---|
| [Birth entry](../frontend/src/app/birth/page.tsx#L54) | Good date read-back and explicit AM/PM. Place suggestions can arrive out of order. Year limit is fixed at 2030. | Cancel stale searches, retain the selected city and coordinates together, and validate birth dates against today on client and server. Label exact, approximate and unknown time clearly. |
| [Unknown time](../backend/app/api_extra.py#L724) | Chat has a Moon-chart mode. The home summary still takes one Moon sign, nakshatra and dasha from the stored chart even when time is unknown. | Apply the same day-boundary uncertainty checks to the greeting, matching and exports. For a day with two possible Moon signs, show both or omit the claim. |
| [Matching](../frontend/src/app/matching/page.tsx#L25) | The role and displayed gender are initialized from the active profile even if the user changes the selection. The second selection can become stale. | Reload role context when the first selection changes, clear an identical partner, reject duplicate IDs server-side and invalidate prior results on edits. Confirm both names before calculating. |
| [Partner birth time](../backend/app/api_extra.py#L103) | A manually entered partner needs a time and an ambiguous clock time silently selects the first occurrence. [Dasha context](../backend/app/astro/matching.py#L449) uses houses even when time is unknown. | Reuse birth onboarding's clock ambiguity handling, support unknown time without a guess, and suppress house-based flags when time is unknown. |
| [Matching results](../frontend/src/app/matching/page.tsx#L74) | Score, exceptions, technical rules and doshas dominate the response. | Lead with what the score covers and its limits, then two discussion prompts. Put technical material in expandable sections. Keep genuine caveats visible. |
| [Muhurta](../frontend/src/app/muhurta/page.tsx#L9) | Date defaults use UTC. Early morning India can start on yesterday. New birth forms no longer capture residence, so a blank place can silently use birthplace. | Use the chosen location's calendar date, show city and time zone before search and label the source. Exclude already elapsed slots for today. Clear outdated results after edits. Offer calendar export after verification. |
| [Prashna](../backend/app/astro/prashna.py#L201) | Standalone Health and Legal topics can display favourable or unfavourable scores. Chat has stricter boundaries. | Use one safety policy across services. Avoid a directional verdict for recovery, medical outcomes or legal decisions. Check child profiles across chat, standalone services and core answers. |
| [Annual chart](../frontend/src/app/varshaphala/page.tsx#L9) | Every year-field change can send a request. The page leads with numerous technical values. | Submit only a valid completed year, label the solar-return interval, lead with a short optional overview and group tables by purpose. |
| [Predictions](../frontend/src/app/predictions/page.tsx#L48) | The page exists without a clear navigation link. The core card path returns before the usual prediction-saving call. | Define which forecasts qualify for tracking, save those with their exact window and engine version, and add a link to the history. Separate missed, unanswered, partial and outside-window outcomes. |
| [Coverage](../frontend/src/app/coverage/page.tsx#L22) | Internal phase and synthetic chart statistics are exposed next to user services. | Move diagnostics under advanced tools and explain that frequency in synthetic charts does not measure predictive success. |

The calculation documentation, fingerprints, versioned fixtures, parity tests and explicit uncertainty mechanisms are worth preserving. They test calculation consistency. To evaluate predictive performance separately, freeze the forecast and time window before the event, show the outcome response rate and compare like-for-like events. Never translate a rule score into an empirical probability.

## 4. Mobile experience, language and reliability

| Finding | Change and acceptance test |
|---|---|
| **Measured** at 360 px, the dashboard document was 607 px wide. The [header actions](../frontend/src/app/dashboard/page.tsx#L129) overflowed the viewport. Other sampled routes stayed at 360 px in their initial state. | Wrap actions, group downloads and keep technical tables scrollable inside their own container. Test 320, 360, 390 and 430 px, large text, Hindi and long names. The document should never scroll sideways. |
| The [composer](../frontend/src/app/chat/page.tsx#L420) is a single line. A long question becomes hard to edit. The menu button is labelled by one initial. | Use a growing text area, a visible Send control, a descriptive menu label, focus management and a scrollable account menu. Avoid moving the reader to the bottom while they are reading older messages. Test with the phone keyboard open. |
| White text against the [accent colours](../frontend/src/app/globals.css#L11) gives contrast ratios of about 3.30 to 1 in light mode and 2.36 to 1 in dark mode. White is used on user messages and buttons. | Use a darker filled accent in light mode and dark foreground on light gold in dark mode. Target at least 4.5 to 1 for regular text. Apply theme at the app root so direct page loads also inherit it. |
| The [listing](../store-listing/STORE_LISTING.md) promises a full Hindi interface. Matching, Muhurta, dashboard, Prashna, annual charts, several errors and much of privacy remain English. | Translate complete journeys, including server labels, fallback text, dates and units. Separate interface language from preferred response language. Until complete, narrow the store claim to the features actually localized. |
| The dashboard offers eight actions and ten chart tabs. Prashna and annual charts are several taps away. | Keep consultation central. Provide one clearly labelled route to charts, tools and saved readings. Put technical chart views under Advanced. Keep account settings and deletion distinct from daily actions. |
| [Password recovery](../frontend/src/app/forgot/page.tsx#L17) treats every error as sent. Account data download suppresses errors. | Preserve a generic response for account existence but display connectivity failures and a retry. Confirm export completion or explain cancellation. Test offline, expired session, provider timeout and account recovery. |
| Chat waits for account, complete history and [home](../backend/app/api_extra.py#L725) together. Home builds a yearly overview although chat uses the brief. Focus triggers a reload. | Load a lightweight profile brief and recent messages first. Paginate older turns and fetch detailed evidence on demand. Cache by profile, fingerprint and local day. Measure first usable composer, time to verified reply and failure rates on slow networks. |
| The [Android wrapper](../android-shell/capacitor.config.ts) loads the live site. Startup and offline recovery depend on a [bundled status page](../android-shell/www/status.html). [Exports](../frontend/src/lib/native.ts) use local cache and the share sheet. | Test cold startup, switching networks during a send, offline retry, Back, keyboard resize, sign-out and share cancellation on the Android emulator and a real device. Expire temporary exports. Back up the sole signing key securely and verify recovery separately. No native build was run in this review. |

## 5. Test results and release plan

The prior backend run on this working tree recorded **1,426 passed and 29 skipped**. The static export rebuilt during this review. The browser checks used local Chrome and a temporary copy of the tests. I did not change the project's tests or product code during the review.

- Initial browser suite with shortened waits showed **1 pass and 12 failures**. This does not imply 12 product defects. [The onboarding test](../frontend/e2e/app.spec.ts#L35) waits for a retired home route even though the app arrived at chat. Update later assumptions about the greeting and the number of available credits too.
- [The chat suite](../frontend/e2e/chat.spec.ts#L7) mocks the account and history but calls the real home endpoint with a fake session. Many cases navigate to login. With a temporary mock for the optional home endpoint and the original timeouts, **11 of 12 chat tests passed**. The remaining test looks for a “My predictions” dialog that the current chat menu does not offer.
- Separate synthetic mobile checks exercised the four-turn quota sequence, reload, the initial service pages and a two-profile switch followed by a fresh load. They surfaced the credit, identity and overflow findings above. They did not evaluate live model wording, deliver email, process a purchase, or verify the production release.
- Run the default core engine and the legacy engine explicitly in CI. Several chat suites select the legacy engine in [test configuration](../backend/tests/conftest.py#L32). Include the main production path, both consent states, known and unknown time, and multiple profiles. Keep inexpensive offline tests separate from human review of live-model responses using synthetic inputs.

### Proposed sequence

| Order | Work | Evidence required to close |
|---|---|---|
| 1 · Before rollout | Fix mixed profiles, label the chart subject, protect history, exempt safety and clarification, verify public privacy text | No stale dasha after switches, no accidental history deletion, no charge for an unanswered request, no release placeholders |
| 2 · Next product iteration | Shorten the greeting, show the balance upfront, fix overflow, improve composer and contrast, repair browser tests | Complete registration through an answered question on a small screen in English and Hindi. The browser suite runs without stale routes. |
| 3 · Consistency across services | Align uncertain birth times, matching roles, event classification, local dates and sensitive topics | One synthetic family produces consistent subjects, chart facts and limitations across chat, tools and reports |
| 4 · Ongoing quality | Introduce per-profile memory controls, forecast tracking, human language review and performance monitoring | Report correction rate, useful first answers, charge disputes, unsupported claims, response latency and outcome coverage separately |

Defer new paid bundles, engagement notifications and additional prediction features until the identity and charging checks pass. The fastest way to improve repeat use is to make the first consultation useful, consistent and easy to resume.
