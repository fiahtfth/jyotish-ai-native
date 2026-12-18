"use client";
import { useI18n } from "@/lib/i18n";

export default function Terms() {
  const { t } = useI18n();
  return (
    <main className="min-h-screen flex justify-center p-6">
      <article className="w-full max-w-2xl space-y-5 text-[15px] leading-relaxed">
        <h1 className="font-serif-astro text-3xl">{t("termsTitle")}</h1>
        <p className="text-sm text-muted">{t("termsDate")}</p>
        <p>{t("termsService")}</p>
        <p>{t("aiDisclosure")}</p>
        <p>{t("termsData")}</p>
        <p>{t("termsAccuracy")}</p>
        <h2 className="text-xl font-semibold">Credits and payments</h2>
        <p>Daily credits reset at midnight UTC. Unused daily credits expire. Gift credits and purchased packs remain until used or you delete the account. Credits can only be spent on readings in Jyotish AI and cannot be transferred or exchanged for cash.</p>
        <p>When offered, packs are one-time purchases through Google Play. Review the price, bonus and credit count before confirming. No subscription renews automatically. If a payment is pending, check its status before buying again. For refund requests, use your Google Play order history. Reversed purchases remove the related credits, including bonuses, and may pause further purchases for review.</p>
        <p>{t("termsChoice")}</p>
        <p><a href="/privacy" className="underline">{t("privacyPolicy")}</a></p>
        <p><a href="/login" className="underline">{t("back")}</a></p>
      </article>
    </main>
  );
}
