"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useI18n } from "@/lib/i18n";

export default function AppNav() {
  const { t } = useI18n();
  const path = usePathname() || "";
  const main = [["/home", t("navHome")], ["/chat", t("navChat")], ["/matching", t("svcMatching")],
    ["/muhurta", t("svcMuhurta")], ["/predictions", t("myPredictions")]];
  const on = (h: string) => path === h || path.startsWith(h + "/");
  const cls = (a: boolean) => `whitespace-nowrap rounded-lg px-3 py-1.5 text-sm ${a ? "bg-accentsoft text-accent font-medium" : "text-muted hover:text-accent"}`;
  return (
    <div className="flex w-full items-center gap-1 border-b border-bord bg-card px-2 py-1.5">
      <nav aria-label={t("navMain")} className="flex min-w-0 flex-1 items-center gap-1 overflow-x-auto">
        {main.map(([href, label]) => (
          <Link key={href} href={href} aria-current={on(href) ? "page" : undefined} className={cls(on(href))}>{label}</Link>
        ))}
      </nav>
    </div>
  );
}
