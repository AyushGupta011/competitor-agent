"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

interface NavShellProps {
  companyId?: string;
  companyName?: string;
  children: React.ReactNode;
}

export function NavShell({ companyId, companyName, children }: NavShellProps) {
  const pathname = usePathname();

  const companyNav = companyId
    ? [
        { code: "01", href: `/companies/${companyId}/profile`, label: "Intelligence Profile" },
        { code: "02", href: `/companies/${companyId}/interview`, label: "AI Interview (10 Q)" },
        { code: "03", href: `/companies/${companyId}/signal-stack`, label: "Signal Stack" },
        { code: "04", href: `/companies/${companyId}/sources`, label: "Source Manager" },
        { code: "05", href: `/companies/${companyId}/feed`, label: "Intelligence Feed" },
        { code: "06", href: `/companies/${companyId}/brief`, label: "Monday Brief" },
        { code: "07", href: `/companies/${companyId}/settings`, label: "Settings & Jobs" },
      ]
    : [];

  return (
    <div className="min-h-screen bg-[#f7f5f0] text-[#141413]">
      <header className="sticky top-0 z-20 border-b border-[#ded9ce] bg-[#f7f5f0]/95 backdrop-blur-sm">
        <div className="mx-auto flex h-14 max-w-7xl items-center justify-between gap-4 px-5 sm:px-8">
          <div className="flex items-center gap-3">
            <Link href="/" className="group flex items-center gap-2.5">
              <svg
                width="18"
                height="18"
                viewBox="0 0 18 18"
                fill="none"
                aria-hidden="true"
                className="text-[#0f4c3a]"
              >
                <rect x="1.5" y="10" width="3.5" height="6.5" fill="currentColor" />
                <rect x="7.25" y="6" width="3.5" height="10.5" fill="currentColor" />
                <rect x="13" y="1.5" width="3.5" height="15" fill="currentColor" />
              </svg>
              <span className="font-mono text-xs font-semibold uppercase tracking-[0.18em] text-[#141413]">
                Signal Stack
              </span>
            </Link>
            {companyName && (
              <>
                <span className="text-[#c7c0b1]">/</span>
                <span className="font-serif text-base font-medium text-[#141413]">
                  {companyName}
                </span>
              </>
            )}
          </div>

          <div className="flex items-center gap-4">
            <Link
              href="/"
              className={`font-mono text-xs tracking-wide transition ${
                pathname === "/"
                  ? "font-semibold text-[#0f4c3a] underline underline-offset-4"
                  : "text-[#57534e] hover:text-[#141413]"
              }`}
            >
              Company Directory
            </Link>
          </div>
        </div>

        {companyNav.length > 0 && (
          <nav className="border-t border-[#ded9ce] bg-[#efece5] px-5 py-2 lg:hidden">
            <div className="flex gap-1.5 overflow-x-auto">
              {companyNav.map((item) => {
                const active = pathname === item.href;
                return (
                  <Link
                    key={item.href}
                    href={item.href}
                    className={`shrink-0 px-2.5 py-1 font-mono text-[11px] transition ${
                      active
                        ? "bg-[#0f4c3a] font-medium text-white"
                        : "text-[#57534e] hover:bg-[#e4dfd4] hover:text-[#141413]"
                    }`}
                  >
                    {item.code} {item.label}
                  </Link>
                );
              })}
            </div>
          </nav>
        )}
      </header>

      <div className="mx-auto max-w-7xl px-5 py-8 sm:px-8">
        {companyNav.length > 0 ? (
          <div className="grid gap-8 lg:grid-cols-[224px_minmax(0,1fr)] lg:gap-10">
            <aside className="hidden lg:block">
              <div className="sticky top-22">
                <div className="pb-2.5 font-mono text-[10px] font-semibold uppercase tracking-[0.16em] text-[#847e74]">
                  Intelligence Desk
                </div>
                <nav className="border-t border-[#ded9ce]">
                  {companyNav.map((item) => {
                    const active = pathname === item.href;
                    return (
                      <Link
                        key={item.href}
                        href={item.href}
                        className={`flex items-center gap-3 border-b border-[#ded9ce] px-3 py-2.5 text-xs transition ${
                          active
                            ? "border-l-2 border-l-[#0f4c3a] bg-white font-semibold text-[#0f4c3a]"
                            : "text-[#57534e] hover:bg-[#efece5] hover:text-[#141413]"
                        }`}
                      >
                        <span className="font-mono text-[11px] text-[#847e74]">{item.code}</span>
                        <span>{item.label}</span>
                      </Link>
                    );
                  })}
                </nav>
              </div>
            </aside>
            <main className="min-w-0">{children}</main>
          </div>
        ) : (
          <main className="min-w-0">{children}</main>
        )}
      </div>
    </div>
  );
}
