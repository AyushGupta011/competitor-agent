"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { NavShell } from "@/components/NavShell";
import {
  AlertBanner,
  Button,
  INPUT_CLASS,
  PageHeader,
  SELECT_CLASS,
  StatusTag,
} from "@/components/ui";
import { api, Company, HealthResponse, ResearchRunResponse } from "@/lib/api";

const SAMPLE_COMPANIES = [
  { name: "Stripe", url: "https://stripe.com" },
  { name: "Linear", url: "https://linear.app" },
  { name: "Notion", url: "https://www.notion.so" },
  { name: "Shopify", url: "https://www.shopify.com" },
  { name: "Watershed", url: "https://watershed.com" },
];

export default function CompanySetupPage() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [companies, setCompanies] = useState<Company[]>([]);
  const [name, setName] = useState("");
  const [websiteUrl, setWebsiteUrl] = useState("");
  const [busy, setBusy] = useState(false);
  const [researchingId, setResearchingId] = useState<string | null>(null);
  const [researchResult, setResearchResult] = useState<ResearchRunResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function refreshAll() {
    try {
      const [h, list] = await Promise.all([api.health(), api.listCompanies()]);
      setHealth(h);
      setCompanies(list);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load backend state");
    }
  }

  useEffect(() => {
    void refreshAll();
  }, []);

  async function handleCreateAndResearch(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setResearchResult(null);
    setBusy(true);
    try {
      const { company } = await api.createCompany(name, websiteUrl);
      await refreshAll();
      setResearchingId(company.id);
      const res = await api.runResearch(company.id);
      setResearchResult(res);
      await refreshAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Setup or research failed");
    } finally {
      setBusy(false);
      setResearchingId(null);
    }
  }

  async function handleRunResearch(companyId: string) {
    setError(null);
    setResearchResult(null);
    setResearchingId(companyId);
    try {
      const res = await api.runResearch(companyId);
      setResearchResult(res);
      await refreshAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Research failed");
    } finally {
      setResearchingId(null);
    }
  }

  return (
    <NavShell>
      <div className="space-y-8">
        <PageHeader
          eyebrow="Workspace Directory"
          title="Company Setup"
          description="Register any company name and public URL to crawl initial pages, separate cited facts from assumptions, and launch the 10-question discovery interview."
          actions={
            health && (
              <div className="border border-[#ded9ce] bg-white px-3.5 py-2 font-mono text-[11px] text-[#57534e]">
                <div className="flex items-center gap-3">
                  <span>
                    API{" "}
                    <strong className="font-semibold text-[#0f4c3a]">{health.status}</strong>
                  </span>
                  <span className="text-[#c7c0b1]">|</span>
                  <span>
                    {health.pgvector ? "pgvector ready" : "pgvector missing"}
                  </span>
                </div>
              </div>
            )
          }
        />

        {error && <AlertBanner tone="danger">{error}</AlertBanner>}

        <section className="border border-[#ded9ce] bg-white p-6">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#efece5] pb-4">
            <div>
              <h2 className="text-sm font-semibold text-[#141413]">New Intelligence Dossier</h2>
              <p className="text-xs text-[#57534e]">
                No pre-configured competitors or questions; initial research runs live against the
                target website.
              </p>
            </div>
            <select
              aria-label="Load sample company"
              defaultValue=""
              onChange={(e) => {
                const chosen = SAMPLE_COMPANIES.find((c) => c.name === e.target.value);
                if (chosen) {
                  setName(chosen.name);
                  setWebsiteUrl(chosen.url);
                }
              }}
              className={`${SELECT_CLASS} py-1.5 font-mono text-xs`}
            >
              <option value="" disabled>
                Load sample company...
              </option>
              {SAMPLE_COMPANIES.map((c) => (
                <option key={c.name} value={c.name}>
                  {c.name}
                </option>
              ))}
            </select>
          </div>

          <form onSubmit={handleCreateAndResearch} className="mt-5 grid gap-4 sm:grid-cols-[1fr_1.2fr_auto]">
            <div>
              <label className="mb-1.5 block font-mono text-[11px] uppercase tracking-wider text-[#57534e]">
                Company Name
              </label>
              <input
                type="text"
                required
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="e.g. Acme Corp"
                className={INPUT_CLASS}
              />
            </div>
            <div>
              <label className="mb-1.5 block font-mono text-[11px] uppercase tracking-wider text-[#57534e]">
                Website URL
              </label>
              <input
                type="text"
                required
                value={websiteUrl}
                onChange={(e) => setWebsiteUrl(e.target.value)}
                placeholder="https://www.acmecorp.com"
                className={INPUT_CLASS}
              />
            </div>
            <div className="flex items-end">
              <Button type="submit" disabled={busy} className="h-[38px] w-full sm:w-auto">
                {busy ? "Crawling & Researching..." : "Create & Run Research"}
              </Button>
            </div>
          </form>
        </section>

        {researchResult && (
          <section className="border border-[#b7dec7] border-l-4 border-l-[#0f4c3a] bg-white p-6">
            <div>
              <h2 className="font-serif text-xl font-medium text-[#141413]">
                Research Complete: {researchResult.company.name}
              </h2>
            </div>
            <p className="mt-2 text-sm leading-relaxed text-[#57534e]">
              {researchResult.company.summary}
            </p>
            <div className="mt-4 flex flex-wrap gap-3 font-mono text-xs text-[#57534e]">
              <span>Industry: {researchResult.company.industry}</span>
              <span className="text-[#c7c0b1]">/</span>
              <span className="text-[#14532d]">
                Verified facts: {researchResult.verified_count}
              </span>
              <span className="text-[#c7c0b1]">/</span>
              <span className="text-[#7c3d0b]">
                Assumptions: {researchResult.assumption_count}
              </span>
              <span className="text-[#c7c0b1]">/</span>
              <span>Search hits: {researchResult.search_results_count}</span>
            </div>

            <div className="mt-4 border-t border-[#efece5] pt-3">
              <div className="font-mono text-[11px] uppercase tracking-wider text-[#847e74]">
                Crawled Pages
              </div>
              <div className="mt-2 space-y-1">
                {researchResult.crawled_pages.map((p) => (
                  <div key={p.url} className="font-mono text-xs text-[#57534e]">
                    <span className="text-[#141413]">[{p.status_code || "BLOCKED"}]</span> {p.url}{" "}
                    <span className="text-[#847e74]">
                      ({p.chars_extracted} chars
                      {p.blocked_reason ? `, blocked: ${p.blocked_reason}` : ""}
                      {p.error ? `, error: ${p.error}` : ""})
                    </span>
                  </div>
                ))}
              </div>
            </div>

            <div className="mt-5 flex flex-wrap gap-3">
              <Link
                href={`/companies/${researchResult.company.id}/profile`}
                className="border border-[#c7c0b1] bg-[#f7f5f0] px-3.5 py-2 text-xs font-medium text-[#141413] hover:bg-[#efece5]"
              >
                Review & Edit Profile
              </Link>
              <Link
                href={`/companies/${researchResult.company.id}/interview`}
                className="bg-[#0f4c3a] px-3.5 py-2 text-xs font-medium text-white hover:bg-[#0a382a]"
              >
                Start 10-Question Interview
              </Link>
            </div>
          </section>
        )}

        <section className="border border-[#ded9ce] bg-white">
          <div className="flex items-center justify-between border-b border-[#ded9ce] bg-[#efece5] px-6 py-3">
            <h2 className="font-mono text-[11px] font-semibold uppercase tracking-[0.14em] text-[#57534e]">
              Tracked Companies ({companies.length})
            </h2>
          </div>

          {companies.length === 0 ? (
            <div className="p-8 text-sm text-[#57534e]">
              No companies added yet. Enter any company name and website URL above to get started.
            </div>
          ) : (
            <div className="divide-y divide-[#ded9ce]">
              {companies.map((c) => (
                <div
                  key={c.id}
                  className="flex flex-col justify-between gap-5 px-6 py-5 lg:flex-row lg:items-center"
                >
                  <div className="max-w-2xl">
                    <div className="flex flex-wrap items-baseline gap-2.5">
                      <Link
                        href={`/companies/${c.id}/brief`}
                        className="font-serif text-xl font-medium text-[#141413] hover:text-[#0f4c3a]"
                      >
                        {c.name}
                      </Link>
                      <a
                        href={c.website_url}
                        target="_blank"
                        rel="noreferrer"
                        className="font-mono text-xs text-[#1e40af] hover:underline"
                      >
                        {c.website_url}
                      </a>
                      {c.industry && <StatusTag>{c.industry}</StatusTag>}
                    </div>
                    <p className="mt-1.5 text-sm leading-relaxed text-[#57534e]">
                      {c.summary || "Not researched yet."}
                    </p>
                  </div>

                  <div className="flex flex-wrap items-center gap-1.5 font-mono text-[11px]">
                    <button
                      type="button"
                      disabled={researchingId === c.id}
                      onClick={() => void handleRunResearch(c.id)}
                      className="border border-[#c7c0b1] bg-white px-2.5 py-1.5 text-[#57534e] hover:border-[#847e74] hover:text-[#141413] disabled:opacity-45"
                    >
                      {researchingId === c.id ? "Researching..." : "Re-run Research"}
                    </button>
                    <Link
                      href={`/companies/${c.id}/profile`}
                      className="border border-[#ded9ce] bg-[#f7f5f0] px-2.5 py-1.5 text-[#141413] hover:bg-[#efece5]"
                    >
                      Profile
                    </Link>
                    <Link
                      href={`/companies/${c.id}/interview`}
                      className="border border-[#ded9ce] bg-[#f7f5f0] px-2.5 py-1.5 text-[#141413] hover:bg-[#efece5]"
                    >
                      Interview
                    </Link>
                    <Link
                      href={`/companies/${c.id}/sources`}
                      className="border border-[#ded9ce] bg-[#f7f5f0] px-2.5 py-1.5 text-[#141413] hover:bg-[#efece5]"
                    >
                      Sources
                    </Link>
                    <Link
                      href={`/companies/${c.id}/feed`}
                      className="border border-[#ded9ce] bg-[#f7f5f0] px-2.5 py-1.5 text-[#141413] hover:bg-[#efece5]"
                    >
                      Feed
                    </Link>
                    <Link
                      href={`/companies/${c.id}/brief`}
                      className="bg-[#0f4c3a] px-2.5 py-1.5 font-medium text-white hover:bg-[#0a382a]"
                    >
                      Monday Brief
                    </Link>
                    <Link
                      href={`/companies/${c.id}/settings`}
                      className="border border-[#ded9ce] bg-white px-2.5 py-1.5 text-[#57534e] hover:bg-[#efece5] hover:text-[#141413]"
                    >
                      Settings
                    </Link>
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>
    </NavShell>
  );
}
