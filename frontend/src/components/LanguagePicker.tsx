"use client";
import { useI18n, type Lang } from "@/lib/i18n";

const languages = [
  ["en", "English"], ["hi", "हिन्दी"], ["hinglish", "Hinglish"],
] as const;

export default function LanguagePicker({ compact, disabled }: { compact?: boolean; disabled?: boolean }) {
  const { t, lang, setLang } = useI18n();
  if (compact) return (
    <select aria-label={t("language")} value={lang} onChange={e => setLang(e.target.value as Lang)}
      className="border border-bord rounded-lg px-3 py-2 text-sm bg-transparent">
      {languages.map(([id, label]) => <option key={id} value={id}>{label}</option>)}
    </select>
  );
  return (
    <fieldset disabled={disabled} className="px-3 pb-3 min-w-0">
      <legend className="py-2">{t("language")}</legend>
      <div className="flex rounded-xl border border-bord p-1 gap-1">
        {languages.map(([id, label]) => (
          <button key={id} type="button" aria-pressed={lang === id} onClick={() => setLang(id)}
            className={"flex-1 rounded-lg py-2.5 text-sm font-medium disabled:opacity-60 " +
              (lang === id ? "bg-accent text-white" : "hover:bg-accent/10")}>{label}</button>
        ))}
      </div>
    </fieldset>
  );
}
