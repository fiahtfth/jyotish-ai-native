"use client";
// DRAFT privacy policy — must be reviewed by a lawyer (India DPDP Act 2023,
// and GDPR if serving EU users). Operator details come from environment
// variables (NEXT_PUBLIC_LEGAL_NAME, NEXT_PUBLIC_GRIEVANCE_OFFICER,
// NEXT_PUBLIC_HOSTING_REGION, NEXT_PUBLIC_RETENTION_PERIOD) and show a clear
// "to be filled" text until the operator sets them.
import { useEffect, useState } from "react";
import { api, errMsg, token, type Me } from "@/lib/api";
import { useI18n } from "@/lib/i18n";

const TBD = "— to be filled by operator";
const LEGAL_NAME = process.env.NEXT_PUBLIC_LEGAL_NAME || TBD;
const GRIEVANCE = process.env.NEXT_PUBLIC_GRIEVANCE_OFFICER || TBD;
const HOSTING = process.env.NEXT_PUBLIC_HOSTING_REGION || TBD;
const BACKUPS = process.env.NEXT_PUBLIC_RETENTION_PERIOD || TBD;

function AiConsent() {
  const { t } = useI18n();
  const [me, setMe] = useState<Me | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => {
    if (token()) api.me().then(setMe).catch(() => {});
  }, []);
  if (!me) return null;
  const on = me.ai_processing_enabled !== false;
  async function toggle() {
    setErr("");
    try {
      if (on) await api.withdrawConsent(); else await api.resumeConsent();
      setMe(m => m ? { ...m, ai_processing_enabled: !on } : m);
    } catch (e) { setErr(errMsg(e)); }
  }
  return (
    <div id="ai-consent" className="border border-bord rounded-lg p-3 space-y-2 text-sm">
      <div>{t(on ? "aiStatusOn" : "aiStatusOff")}</div>
      <button type="button" onClick={toggle} className="border border-bord rounded-lg px-3 py-1.5">
        {t(on ? "aiWithdraw" : "aiResume")}
      </button>
      {err && <div className="text-red-500">{err}</div>}
    </div>
  );
}

export default function Privacy() {
  const { t } = useI18n();
  return (
    <main className="min-h-screen flex justify-center [background:inherit] p-6">
      <article className="w-full min-w-0 max-w-2xl space-y-4 text-[15px] leading-relaxed [overflow-wrap:anywhere]">
        <h1 className="font-serif-astro text-3xl">{t("privTitle")}</h1>
        <p className="text-sm text-muted">{t("privNote")}</p>
        <p className="text-sm text-muted">{LEGAL_NAME === TBD ? "Draft policy. " : ""}Operator: {LEGAL_NAME}. Grievance officer / contact: {GRIEVANCE}.</p>

        <h2 className="text-xl font-semibold">{t("privCollect")}</h2>
        <ul className="list-disc pl-6 space-y-1">
          <li>Account details: email address, display name, and a one-way hash of your password.</li>
          <li>Birth details: date, time, place and coordinates of birth, used to calculate your chart.</li>
          <li>Your conversations, your feedback on readings and any outcomes you report, and key details the chat remembers from what you share. Those details are stored with the conversation for the selected birth profile.</li>
          <li>Optional gender, if you add it (used only for compatibility matching).</li>
          <li>Places you type for Panchang, muhurta and Prashna are saved in that conversation.</li>
          <li>Chat can notice topics you return to and remember goals you state. Impressions about your motivations are tentative. We don’t create a separate psychological profile.</li>
          <li>For a one-time match, wait for the matching prompts before entering the other person’s birth details. Dates and times entered at those prompts are held temporarily in server memory. The chat saves the result and hides those birth details. A saved family profile stays on your account.</li>
          <li>Credit records: the free credits granted to your account and the credits used for readings. Setup, clarifications and private safety replies are free.</li>
          <li>Numerology uses your profile’s date of birth and the spelling of your name. Optional calculator inputs are not saved to your profile or sent to AI. For a mobile number the calculator sends only digit counts. Anything you type directly in chat is handled as a chat message.</li>
          <li>Palm readings: if you scan your palm, you can share up to three photos of the same hand. We resize each photo, remove metadata, use it for that reading and discard it. We keep the latest written reading and line observations for each hand with the selected birth profile. Scanning a family member’s or friend’s palm requires their permission, same as their birth details.</li>
          <li>Birth profiles of family members and friends are stored under your account on your assurance that you have their permission. If they are under 18, you confirm you are their parent or guardian. Accounts are for people aged 18 or older.</li>
          <li>Shared birth profiles require your confirmation that you have permission to use those details. The optional forecast follow-up setting controls whether the chat asks you to report outcomes.</li>
        </ul>

        <h2 className="text-xl font-semibold">{t("privWhy")}</h2>
        <p>Only to provide the service: calculating your chart and answering your questions. We do not sell your data or use it for advertising.</p>

        <h2 className="text-xl font-semibold">{t("privAI")}</h2>
        <p>{t("aiDisclosure")} External AI replies are included in the service terms accepted at signup.</p>
        <p>To write a reply, your date and place of birth (and current city, if set), a summary of your chart, derived numerology results where relevant, and the text of your recent chat messages are sent to Google (Gemini), Groq and/or OpenRouter, depending on which are configured. When you scan your palm, Google (Gemini) receives the photos together with your palm question and any available line measurements and overlay. The app compares the reading with other available information from your profile. Later replies may use the written palm observations for that profile without sending the photos again. These providers may process data on servers outside India. We send what is needed for the reply and do not send your email or password.</p>
        <p>You can withdraw consent for AI processing at any time without deleting your account. Chat then gives computed chart facts only, and nothing is sent to these providers.</p>
        <AiConsent />
        <p>The optional 90-day job offer study compares chart methods with job search stage. If you join,
          we link your stage, optional interview date, calculated signals, time precision, study period and
          check-in to your profile. Study calculations run on our server. We report results in aggregate.
          Withdraw and delete your study record under Preferences at any time.</p>

        <h2 className="text-xl font-semibold">{t("privStorage")}</h2>
        <h3 className="font-semibold">Payments and credits</h3>
        <p>Google Play processes optional in-app purchases on supported Android installations. We send random or hashed account and checkout identifiers to Play. We receive purchase references, product, country, currency, amounts and order status to confirm payment, credit your account and handle refunds. We do not receive your bank or card details. Purchase tokens are encrypted while being processed. Billing support staff can review payment and credit activity.</p>
        <p>Data is stored in our database (hosting region: {HOSTING}) for as long as your account exists. Deleting your account removes your account, birth details, conversations, wallet balance and personal credit history right away. We retain limited order records without the account link, token hashes to prevent duplicate claims, usage totals and administrative audit records for accounting, dispute handling and fraud prevention. Backups and logs are kept for a limited period after deletion: {BACKUPS}. Data held by AI providers is governed by their own terms.</p>
        <h2 className="text-xl font-semibold">Security incidents</h2>
        <p>If a breach of personal data affects you, we will tell you and the Data Protection Board of India without undue delay, as the law requires, saying what happened and what you can do.</p>

        <h2 className="text-xl font-semibold">{t("privRights")}</h2>
        <ul className="list-disc pl-6 space-y-1">
          <li>Download everything we hold about you: Account settings → Privacy and data → “Download my data”.</li>
          <li>Ask “What do you remember about me?” to see key details saved from your current conversation. Deleting a conversation clears those notes with the messages. Birth details, saved milestones and saved palm observations remain.</li>
          <li>Use Account settings → Reading Tools → Palmistry to pause use of saved palm observations or remove the saved reading. Previous interpretations may still appear in chat history or saved forecast records.</li>
          <li>To withdraw AI consent, open Account settings → Privacy and data → “Withdraw AI consent”.</li>
          <li><a href="/delete-account" className="underline underline-offset-4">Delete your account</a> in the Android app or request deletion by email, even if you no longer have the app.</li>
          <li>For complaints or anything else, contact the grievance officer: {GRIEVANCE}.</li>
        </ul>

        <h2 className="text-xl font-semibold">{t("privAdvice")}</h2>
        <p>Readings are traditional astrological interpretation, not medical, legal, financial or psychological advice.</p>

        {/* The server chooses the home document by hostname, outside Next routing. */}
        {/* eslint-disable-next-line @next/next/no-html-link-for-pages */}
        <p><a href="/" className="underline">{t("back")}</a></p>
      </article>
    </main>
  );
}
