import type { Key, Lang } from "@/lib/i18n";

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
const LAGNA_KEYS: Record<string, Key> = {
  aries: "lagnaAries", taurus: "lagnaTaurus", gemini: "lagnaGemini", cancer: "lagnaCancer",
  leo: "lagnaLeo", virgo: "lagnaVirgo", libra: "lagnaLibra", scorpio: "lagnaScorpio",
  sagittarius: "lagnaSagittarius", capricorn: "lagnaCapricorn", aquarius: "lagnaAquarius", pisces: "lagnaPisces",
};
const DASHA_KEYS: Record<string, Key> = {
  sun: "dashaSun", moon: "dashaMoon", mars: "dashaMars", mercury: "dashaMercury",
  jupiter: "dashaJupiter", venus: "dashaVenus", saturn: "dashaSaturn", rahu: "dashaRahu", ketu: "dashaKetu",
};
const SIGN_HI: Record<string, string> = {
  aries: "मेष", taurus: "वृषभ", gemini: "मिथुन", cancer: "कर्क", leo: "सिंह", virgo: "कन्या",
  libra: "तुला", scorpio: "वृश्चिक", sagittarius: "धनु", capricorn: "मकर", aquarius: "कुंभ", pisces: "मीन",
};

const norm = (s: string) => s.toLowerCase().replace(/[^a-z]/g, "");

type Translate = (k: Key, vars?: Record<string, string>) => string;

// Deterministic positive personality line: nakshatra first, moon sign as fallback.
export function personalityLine(nakshatra: string | null | undefined, moonSign: string | null | undefined, lang: Lang, t: Translate): string | null {
  let nk = norm(nakshatra || "");
  nk = NAK_ALIASES[nk] ?? nk;
  if (nakshatra && NAK_KEYS[nk]) {
    const name = lang === "hi" ? (NAK_HI[nk] ?? nakshatra) : nakshatra;
    return t("persNakshatra", { nakshatra: name, traits: t(NAK_KEYS[nk]) });
  }
  const sg = norm(moonSign || "");
  if (moonSign && MOON_KEYS[sg]) {
    const name = lang === "hi" ? (SIGN_HI[sg] ?? moonSign) : moonSign;
    return t("persMoon", { sign: name, traits: t(MOON_KEYS[sg]) });
  }
  return null;
}

export function lagnaStyle(lagna: string | null | undefined, lang: Lang, t: Translate): string | null {
  const key = LAGNA_KEYS[norm(lagna || "")];
  if (!lagna || !key) return null;
  return `${lang === "hi" ? "बाहरी तौर पर," : "Outwardly,"} ${t(key)}`;
}

function mahaLord(dasha: unknown): string {
  if (typeof dasha === "string") return dasha.split(/\s+major period/i)[0];
  if (dasha && typeof dasha === "object" && "maha" in dasha) {
    return typeof dasha.maha === "string" ? dasha.maha : "";
  }
  return "";
}

export function dashaTheme(dasha: unknown, _lang: Lang, t: Translate): string | null {
  const key = DASHA_KEYS[norm(mahaLord(dasha))];
  return key ? t(key) : null;
}
