"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { NavShell } from "@/components/NavShell";
import { AlertBanner, PageHeader, StatusTag } from "@/components/ui";
import { api, Company, SourceCategory, SourceItem, SourceListResponse } from "@/lib/api";

const CATEGORY_LABELS: Record<SourceCategory, { code: string; title: string; subtitle: string }> = {
  customers: {
    code: "01",
    title: "Customers",
    subtitle: "Buyer pain points, communities, reviews, and demand signals",
  },
  competitors: {
    code: "02",
    title: "Competitors & Substitutes",
    subtitle: "Direct rivals, adjacent substitutes, pricing & product updates",
  },
  market: {
    code: "03",
    title: "Market",
    subtitle: "Industry news, policy/visa shifts, and macro developments",
  },
  internal: {
    code: "04",
    title: "Internal",
    subtitle: "Owned public channels and uploaded sales/support intelligence",
  },
};

export default function SignalStackPage() {
  const params = useParams<{ id: string }>();
  const companyId = params.id;

  const [company, setCompany] = useState<Company | null>(null);
  const [data, setData] = useState<SourceListResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [profile, sources] = await Promise.all([
        api.getProfile(companyId),
        api.listSources(companyId),
      ]);
      setCompany(profile.company);
      setData(sources);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load Signal Stack");
    }
  }, [companyId]);

  useEffect(() => {
    void load();
  }, [load]);

  const approvedByCat = (cat: SourceCategory): SourceItem[] =>
    data?.sources.filter((s) => s.category === cat && s.approved) ?? [];

  return (
    <NavShell companyId={companyId} companyName={company?.name}>
      <div className="space-y-8">
        <PageHeader
          eyebrow="03 / Signal Stack"
          title="Monitored Intelligence Architecture"
          description={`Approved monitoring stack across Customers, Competitors, Market, and Internal channels for ${company?.name || "this company"}.`}
          actions={
            <Link
              href={`/companies/${companyId}/sources`}
              className="bg-[#0f4c3a] px-3.5 py-2 text-xs font-medium tracking-wide text-white hover:bg-[#0a382a]"
            >
              Manage & Discover Sources
            </Link>
          }
        />

        {error && <AlertBanner tone="danger">{error}</AlertBanner>}

        {data && (
          <>
            <section className="grid divide-y divide-[#ded9ce] border border-[#ded9ce] bg-white sm:grid-cols-4 sm:divide-x sm:divide-y-0">
              <div className="p-5">
                <div className="font-mono text-[11px] uppercase tracking-wider text-[#847e74]">
                  Approved Sources
                </div>
                <div className="mt-1 font-serif text-3xl font-medium tabular-nums text-[#0f4c3a]">
                  {data.approved_count}
                </div>
                <div className="mt-1 font-mono text-xs text-[#57534e]">
                  {data.total} total discovered
                </div>
              </div>
              <div className="p-5">
                <div className="font-mono text-[11px] uppercase tracking-wider text-[#847e74]">
                  Competitors / Substitutes
                </div>
                <div className="mt-1 font-serif text-3xl font-medium tabular-nums text-[#141413]">
                  {data.competitors_detected.length}
                </div>
                <div className="mt-1 font-mono text-xs text-[#57534e]">
                  Discovered via search
                </div>
              </div>
              <div className="p-5 sm:col-span-2">
                <div className="font-mono text-[11px] uppercase tracking-wider text-[#847e74]">
                  Detected Competitors & Substitutes
                </div>
                <div className="mt-2.5 flex flex-wrap gap-1.5">
                  {data.competitors_detected.length === 0 ? (
                    <span className="text-xs text-[#847e74]">None discovered yet.</span>
                  ) : (
                    data.competitors_detected.map((comp) => <StatusTag key={comp}>{comp}</StatusTag>)
                  )}
                </div>
              </div>
            </section>

            <div className="grid gap-6 lg:grid-cols-2">
              {(["customers", "competitors", "market", "internal"] as SourceCategory[]).map(
                (cat) => {
                  const items = approvedByCat(cat);
                  const meta = CATEGORY_LABELS[cat];
                  return (
                    <section key={cat} className="border border-[#ded9ce] bg-white">
                      <div className="flex items-start justify-between gap-3 border-b border-[#ded9ce] bg-[#efece5] px-5 py-3.5">
                        <div>
                          <div className="flex items-center gap-2">
                            <span className="font-mono text-xs text-[#847e74]">{meta.code}</span>
                            <h2 className="font-serif text-lg font-medium text-[#141413]">
                              {meta.title}
                            </h2>
                          </div>
                          <p className="mt-0.5 text-xs text-[#57534e]">{meta.subtitle}</p>
                        </div>
                        <StatusTag tone="forest">{items.length} approved</StatusTag>
                      </div>

                      <div className="divide-y divide-[#efece5]">
                        {items.length === 0 ? (
                          <p className="p-5 text-sm text-[#57534e]">
                            No approved sources in this category yet. Approve candidates in Source
                            Manager.
                          </p>
                        ) : (
                          items.map((s) => (
                            <div key={s.id} className="px-5 py-3.5">
                              <div className="flex items-start justify-between gap-3">
                                <a
                                  href={s.url}
                                  target="_blank"
                                  rel="noreferrer"
                                  className="text-sm font-medium text-[#1e40af] hover:underline"
                                >
                                  {s.title}
                                </a>
                                <span className="shrink-0 font-mono text-xs tabular-nums text-[#141413]">
                                  {(s.relevance_score * 100).toFixed(0)}%
                                </span>
                              </div>
                              <p className="mt-1 text-xs leading-relaxed text-[#57534e]">
                                {s.reason_for_inclusion}
                              </p>
                              <div className="mt-1.5 flex flex-wrap gap-2 font-mono text-[11px] text-[#847e74]">
                                <span>health: {s.health_status}</span>
                                {s.limitation_note && (
                                  <span className="text-[#7c3d0b]">
                                    limitation: {s.limitation_note}
                                  </span>
                                )}
                              </div>
                            </div>
                          ))
                        )}
                      </div>
                    </section>
                  );
                }
              )}
            </div>
          </>
        )}
      </div>
    </NavShell>
  );
}
