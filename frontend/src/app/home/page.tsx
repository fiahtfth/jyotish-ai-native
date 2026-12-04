"use client";
import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import AppNav from "@/components/AppNav";
import { api, errMsg, getHome, token, type HomeOverview } from "@/lib/api";
import { useI18n, type Key } from "@/lib/i18n";

const panel = "rounded-xl border border-bord bg-card p-4 sm:p-6";

// Curated positive-trait lookup, keyed by normalized nakshatra / moon-sign name.
const NAK_KEYS: Record<string, Key> = {
  ashwini: "nakAshwini", bharani: "nakBharani", krittika: "nakKrittika", rohini: "nakRohini",
  mrigashira: "nakMrigashira", ardra: "nakArdra", punarvasu: "nakPunarvasu", pushya: "nakPushya",
  ashlesha: "nakAshlesha", magha: "nakMagha", purvaphalguni: "nakPurvaPhalguni", uttaraphalguni: "nakUttaraPhalguni",
  hasta: "nakHasta", chitra: "nakChitra", swati: "nakSwati", vishakha: "nakVishakha",
  anuradha: "nakAnuradha", jyeshtha: "nakJyeshtha", mula: "nakMula", purvaashadha: "nakPurvaAshadha",
  uttaraashadha: "nakUttaraAshadha", shravana: "nakShravana", dhanishta: "nakDhanishta", shatabhisha: "nakShatabhisha",
  purvabhadrapada: "nakPurvaBhadrapada", uttarabhadrapada: "nakUttaraBhadrapada", revati: "nakRevati",
};
const NAK_ALIASES: Record<string, string> = {
  mrigashirsha: "mrigashira", mrigasira: "mrigashira", shatabhishak: "shatabhisha",
  poorvaphalguni: "purvaphalguni", uttaraphalguni2: "uttaraphalguni", poorvaashadha: "purvaashadha",
  poorvabhadrapada: "purvabhadrapada", jyestha: "jyeshtha", shravan: "shravana", dhanishtha: "dhanishta",
};
const NAK_HI: Record<string, string> = {
  ashwini: "अश्विनी", bharani: "भरणी", krittika: "कृत्तिका", rohini: "रोहिणी",
  mrigashira: "मृगशिरा", ardra: "आर्द्रा", punarvasu: "पुनर्वसु", pushya: "पुष्य",
  ashlesha: "आश्लेषा", magha: "मघा", purvaphalguni: "पूर्वफाल्गुनी", uttaraphalguni: "उत्तरफाल्गुनी",
  hasta: "हस्त", chitra: "चित्रा", swati: "स्वाति", vishakha: "विशाखा",
  anuradha: "अनुराधा", jyeshtha: "ज्येष्ठा", mula: "मूल", purvaashadha: "पूर्वाषाढ़ा",
  uttaraashadha: "उत्तराषाढ़ा", shravana: "श्रवण", dhanishta: "धनिष्ठा", shatabhisha: "शतभिषा",
  purvabhadrapada: "पूर्वभाद्रपद", uttarabhadrapada: "उत्तरभाद्रपद", revati: "रेवती",
};
const MOON_KEYS: Record<string, Key> = {
  aries: "moonAries", taurus: "moonTaurus", gemini: "moonGemini", cancer: "moonCancer",
  leo: "moonLeo", virgo: "moonVirgo", libra: "moonLibra", scorpio: "moonScorpio",
  sagittarius: "moonSagittarius", capricorn: "moonCapricorn", aquarius: "moonAquarius", pisces: "moonPisces",
};
const SIGN_HI: Record<string, string> = {
  aries: "मेष", taurus: "वृषभ", gemini: "मिथुन", cancer: "कर्क", leo: "सिंह", virgo: "कन्या",
  libra: "तुला", scorpio: "वृश्चिक", sagittarius: "धनु", capricorn: "मकर", aquarius: "कुंभ", pisces: "मीन",
};

const norm = (s: string) => s.toLowerCase().replace(/[^a-z]/g, "");

// Fallback when /api/home is not available: build the brief from the chart dashboard.
async function briefFromDashboard(): Promise<HomeOverview> {
  const d = await api.chartDashboard();
  const lagnaSign = d.vargas?.D1?.Lagna?.sign;
  const moon = d.planets?.Moon;
  const SIGNS = ["Aries", "Taurus", "Gemini", "Cancer", "Leo", "Virgo", "Libra", "Scorpio", "Sagittarius", "Capricorn", "Aquarius", "Pisces"];
  const today = d.dashas?.date ?? new Date().toISOString().slice(0, 10);
  const cur = d.dashas?.vimshottari?.find(x => x.start <= today && today < x.end);
  return {
    chart_brief: {
      lagna: lagnaSign === undefined ? null : SIGNS[lagnaSign],
      moon_sign: moon?.sign_name ?? "", nakshatra: moon?.nakshatra?.name ?? "",
      current_dasha: cur?.lords?.length ? { maha: cur.lords[0], antar: cur.lords[1] ?? cur.lords[0], until: cur.end } : null,
      time_known: d.time_known !== false,
    },
    year_overview: [], chart_check: { state: "unknown" }, suggested_questions: [],
  };
}

export default function Home() {
  const router = useRouter();
  const { t, lang } = useI18n();
  const [data, setData] = useState<HomeOverview | null>(null);
  const [partial, setPartial] = useState(false);   // /api/home missing: brief only
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [version, setVersion] = useState(0);
  const retry = useCallback(() => { setLoading(true); setError(""); setVersion(v => v + 1); }, []);

  useEffect(() => {
    if (!token()) { router.replace("/login"); return; }
    let active = true;
    (async () => {
      try {
        const h = await getHome();
        if (!active) return;
        if (h) { setData(h); setPartial(false); }
        else {
          setPartial(true);
          setData(await briefFromDashboard().catch(() => null));
        }
      } catch (e) { if (active) setError(errMsg(e)); }
      finally { if (active) setLoading(false); }
    })();
    return () => { active = false; };
  }, [router, version]);

  const ask = (q: string) => router.push(`/chat?q=${encodeURIComponent(q)}`);
  const fmtDate = (d: string) => {
    const dt = new Date(d);
    return isNaN(dt.getTime()) ? d : dt.toLocaleDateString(lang === "hi" ? "hi-IN" : "en-GB", { month: "long", year: "numeric" });
  };

  const brief = data?.chart_brief;
  const dasha = brief?.current_dasha;
  const dashaText = !dasha ? "" : typeof dasha === "string" ? dasha
    : t("homeDashaText", { maha: dasha.maha, antar: dasha.antar, until: fmtDate(dasha.until) });

  // Deterministic positive personality line: nakshatra first, moon sign as fallback.
  let personality = "";
  if (brief) {
    let nk = norm(brief.nakshatra || "");
    nk = NAK_ALIASES[nk] ?? nk;
    if (brief.nakshatra && NAK_KEYS[nk]) {
      const name = lang === "hi" ? (NAK_HI[nk] ?? brief.nakshatra) : brief.nakshatra;
      personality = t("persNakshatra", { nakshatra: name, traits: t(NAK_KEYS[nk]) });
    } else {
      const sg = norm(brief.moon_sign || "");
      if (brief.moon_sign && MOON_KEYS[sg]) {
        const name = lang === "hi" ? (SIGN_HI[sg] ?? brief.moon_sign) : brief.moon_sign;
        personality = t("persMoon", { sign: name, traits: t(MOON_KEYS[sg]) });
      }
    }
  }

  return (
    <div className="mx-auto flex min-h-dvh max-w-3xl flex-col">
      <AppNav />
      <main className="space-y-6 px-4 py-6 sm:px-8">
        <h1 className="font-serif-astro text-3xl sm:text-4xl">{t("homeTitle")}</h1>
        {loading && <p role="status">{t("loading")}</p>}
        {error && (
          <div role="alert" className={panel}>
            <p className="text-red-500">{error}</p>
            <button type="button" onClick={retry} className="mt-3 rounded-lg bg-accent px-4 py-2 text-white">{t("homeRetry")}</button>
          </div>
        )}
        {!loading && !error && (
          <>
            {brief && (
              <section aria-labelledby="h-brief" className={`${panel} space-y-3`}>
                <h2 id="h-brief" className="font-serif-astro text-xl">{t("homeBrief")}</h2>
                <dl className="grid grid-cols-1 gap-3 text-sm sm:grid-cols-3">
                  {[["homeLagna", brief.lagna], ["homeMoon", brief.moon_sign], ["homeNakshatra", brief.nakshatra]].map(([k, v]) => (
                    <div key={k as string}><dt className="text-xs text-muted">{t(k as "homeLagna")}</dt><dd className="text-base font-medium">{v || "—"}</dd></div>
                  ))}
                </dl>
                {dashaText && <p className="text-sm"><span className="text-muted">{t("homeDasha")}: </span>{dashaText}</p>}
                {brief.life_phase && (
                  <div className="rounded-lg bg-accentsoft p-3 text-sm">
                    <p className="font-medium">{brief.life_phase.label}</p>
                    <p className="mt-0.5 text-muted">{brief.life_phase.focus}</p>
                    {brief.life_phase.note && <p className="mt-1">{brief.life_phase.note}</p>}
                  </div>
                )}
                {!brief.time_known && <p role="status" className="rounded-lg bg-accentsoft p-3 text-sm">{t("homeTimeUnknown")}</p>}
              </section>
            )}
            {personality && (
              <section aria-labelledby="h-personality" className={`${panel} space-y-2`}>
                <h2 id="h-personality" className="font-serif-astro text-xl">{t("persTitle")}</h2>
                <p className="text-sm leading-relaxed">{personality}</p>
              </section>
            )}
            {partial && (
              <div role="status" className={`${panel} space-y-3 text-sm`}>
                <p>{t("homeComingSoon")}</p>
                <button type="button" onClick={() => router.push("/chat")} className="rounded-lg bg-accent px-4 py-2 text-white">{t("homeOpenChat")}</button>
              </div>
            )}
            {!partial && !brief && <p className="text-muted">{t("homeEmpty")}</p>}
            {!partial && (
              <>
                {!!data?.suggested_questions?.length && (
                  <section aria-labelledby="h-q" className="space-y-3">
                    <h2 id="h-q" className="font-serif-astro text-xl">{t("homeSuggested")}</h2>
                    <ul className="flex flex-wrap gap-2">
                      {data.suggested_questions.slice(0, 6).map(q => (
                        <li key={q}><button type="button" onClick={() => ask(q)} className="rounded-full border border-bord bg-card px-3 py-1.5 text-sm hover:border-accent">{q}</button></li>
                      ))}
                    </ul>
                  </section>
                )}
              </>
            )}
          </>
        )}
      </main>
    </div>
  );
}
