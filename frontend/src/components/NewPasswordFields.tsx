import { useI18n } from "@/lib/i18n";

export default function NewPasswordFields() {
  const { t } = useI18n();
  return <>
    <p className="text-sm text-muted">{t("passwordHint")}</p>
    {(["newPassword", "confirmPassword"] as const).map(field =>
      <input key={field} type="password" name={field} required minLength={8} maxLength={1024}
        aria-label={t(field)} placeholder={t(field)} autoComplete="new-password"
        className="w-full border border-bord rounded-lg px-3 py-2.5 bg-transparent" />)}
  </>;
}
