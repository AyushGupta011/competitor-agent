from __future__ import annotations

import argparse
import asyncio
import json
import os
import time
from pathlib import Path

from signal_stack.application.services.dedup import SnapshotDedupService
from signal_stack.application.use_cases.analysis import AnalyzeSnapshotsUseCase
from signal_stack.application.use_cases.brief import GenerateMondayBriefUseCase
from signal_stack.application.use_cases.discovery import (
    SourceDiscoveryUseCase,
    SourceManagerUseCase,
)
from signal_stack.application.use_cases.interview import AdaptiveInterviewUseCase
from signal_stack.application.use_cases.monitoring import MonitorSourcesUseCase
from signal_stack.application.use_cases.research import ResearchCompanyUseCase
from signal_stack.infrastructure.config import get_settings
from signal_stack.infrastructure.crawling.feed_adapter import DefaultFeedReaderAdapter
from signal_stack.infrastructure.crawling.fetcher import PoliteWebFetcher
from signal_stack.infrastructure.crawling.probe_adapter import DefaultSourceProbeAdapter
from signal_stack.infrastructure.crawling.search import DuckDuckGoSearchAdapter
from signal_stack.infrastructure.db.repositories import (
    PostgresActionRepository,
    PostgresBriefRepository,
    PostgresCompanyRepository,
    PostgresInterviewRepository,
    PostgresProfileFactRepository,
    PostgresSignalRepository,
    PostgresSnapshotRepository,
    PostgresSourceRepository,
)
from signal_stack.infrastructure.db.session import create_engine_and_sessionmaker
from signal_stack.infrastructure.embeddings import HashedNgramEmbedder
from signal_stack.infrastructure.export.brief_exporter import (
    render_brief_email_text,
    render_brief_html,
    render_brief_pdf,
)
from signal_stack.infrastructure.llm.cache import PostgresLLMCache
from signal_stack.infrastructure.llm.config_loader import load_llm_chains_config
from signal_stack.infrastructure.llm.router import LiteLLMRouter


def _default_founder_answer(company_name: str, question: str, turn_number: int) -> str:
    q_low = question.lower()
    if "meetuniversity" in company_name.lower():
        if "country" in q_low or "geography" in q_low or "destination" in q_low:
            return "Mostly Indian and South Asian students applying to UK, Canada, US, Australia, and Germany."
        if "competitor" in q_low or "alternative" in q_low or "substitute" in q_low:
            return "IDP Education, Leverage Edu, Yocket, ApplyBoard, Shiksha Study Abroad, and local offline agents."
        if "revenue" in q_low or "monetiz" in q_low or "pricing" in q_low or "commission" in q_low:
            return "University placement commissions and premium application/test-prep advisory packages."
        if "risk" in q_low or "visa" in q_low or "policy" in q_low:
            return "Sudden student visa caps or post-study work rule changes in UK, Canada, or Australia."
        return (
            f"For {company_name} (turn {turn_number}): our core priority is higher student-to-enrollment "
            "conversion, transparent university matching, and tracking visa policy or competitor pricing shifts."
        )
    if "linear" in company_name.lower():
        if "competitor" in q_low or "jira" in q_low or "alternative" in q_low:
            return "Jira, Shortcut, GitHub Projects, Asana, and ClickUp for software engineering planning."
        if "customer" in q_low or "buyer" in q_low or "icp" in q_low:
            return "High-velocity SaaS startups and mid-market engineering orgs replacing slow legacy trackers."
        return (
            f"For {company_name} (turn {turn_number}): engineering teams adopt us for speed, keyboard-first workflows, "
            "GitHub/GitLab sync, and AI agent issue triage."
        )
    return (
        f"For {company_name} (turn {turn_number}): enterprise sustainability and finance teams use us for "
        "audit-grade carbon accounting, CSRD/SEC regulatory reporting, and supply-chain emissions tracking."
    )


async def run_company_pipeline(
    *,
    name: str,
    url: str,
    out_prefix: str,
    turns_target: int = 10,
    skip_turn: int | None = 4,
    edit_turn_1: str | None = None,
) -> dict[str, object]:
    t0 = time.perf_counter()
    settings = get_settings()
    chains = load_llm_chains_config(settings.llm_config_path)
    engine, sf = create_engine_and_sessionmaker()

    try:
        llm_router = LiteLLMRouter(
            config=chains,
            cache=PostgresLLMCache(sf),
            cache_enabled=settings.llm_cache_enabled,
            cache_ttl_seconds=settings.llm_cache_ttl_seconds,
            env_getter=lambda k: str(getattr(settings, k.lower(), "") or os.getenv(k, "")),
            rate_limit_wait_seconds=4.0,
        )
        crawler = PoliteWebFetcher(min_host_delay_seconds=0.5, enable_playwright_fallback=True)
        search = DuckDuckGoSearchAdapter()
        probe = DefaultSourceProbeAdapter()
        feed_reader = DefaultFeedReaderAdapter()
        embedder = HashedNgramEmbedder()

        async with sf() as s:
            crepo = PostgresCompanyRepository(s)
            frepo = PostgresProfileFactRepository(s)
            irepo = PostgresInterviewRepository(s)
            srepo = PostgresSourceRepository(s)
            snrepo = PostgresSnapshotRepository(s)
            sigrepo = PostgresSignalRepository(s)
            brepo = PostgresBriefRepository(s)
            arepo = PostgresActionRepository(s)

            company, created = await crepo.create_or_get(name, url)
            print(f"\n=== [{name}] id={company.id} created={created} ===")

            # 1. Research
            research_uc = ResearchCompanyUseCase(crepo, frepo, crawler, search, llm_router)
            res_out = await research_uc.execute(company.id, max_pages=5)
            v_cnt = sum(1 for f in res_out.facts if str(f.fact_type) == "verified")
            a_cnt = len(res_out.facts) - v_cnt
            print(
                f"Research: industry={res_out.company.industry!r} verified={v_cnt} "
                f"assumptions={a_cnt} pages={len(res_out.crawled_pages)}"
            )

            # 2. Adaptive Interview
            interview_uc = AdaptiveInterviewUseCase(crepo, frepo, irepo, llm_router)
            existing_state = await interview_uc.get_state(company.id)
            questions_log: list[dict[str, object]] = []
            while len(existing_state.turns) < turns_target or existing_state.pending_turn is not None:
                state, _, _ = await interview_uc.generate_next_question(company.id)
                pending = state.pending_turn
                if pending is None:
                    break
                should_skip = skip_turn is not None and pending.turn_number == skip_turn
                ans = None if should_skip else _default_founder_answer(name, pending.question, pending.turn_number)
                existing_state = await interview_uc.submit_answer(
                    company.id, pending.id, answer=ans, skip=should_skip
                )
                questions_log.append(
                    {
                        "turn": pending.turn_number,
                        "question": pending.question,
                        "skipped": should_skip,
                        "follow_up_of": str(pending.follow_up_of) if pending.follow_up_of else None,
                    }
                )
                print(f"  Q{pending.turn_number}: {pending.question}")

            if edit_turn_1 and existing_state.turns:
                await interview_uc.submit_answer(
                    company.id, existing_state.turns[0].id, answer=edit_turn_1, skip=False
                )

            # 3. Source Discovery + Approve
            disc_uc = SourceDiscoveryUseCase(
                crepo, frepo, irepo, srepo, crawler, search, probe, llm_router
            )
            mgr_uc = SourceManagerUseCase(crepo, srepo, probe)
            disc_out = await disc_uc.execute(company.id)
            print(
                f"Discovery: scanned={disc_out.candidates_scanned} saved={disc_out.sources_saved} "
                f"competitors={len(disc_out.competitors_found)} {disc_out.competitors_found}"
            )
            all_sources = await mgr_uc.list_sources(company.id)
            to_approve = [src.id for src in all_sources if not src.approved]
            if to_approve:
                await mgr_uc.bulk_approve(company.id, to_approve)
            approved_sources = await mgr_uc.list_sources(company.id, approved_only=True)
            print(f"Approved sources total: {len(approved_sources)}")

            # 4. Monitoring
            mon_uc = MonitorSourcesUseCase(
                crepo,
                srepo,
                snrepo,
                crawler,
                feed_reader,
                probe,
                SnapshotDedupService(snrepo, embedder),
            )
            mon_out = await mon_uc.execute(company.id)
            all_snaps = await snrepo.list_by_company(company.id, limit=200)
            print(
                f"Monitoring: checked={mon_out.sources_checked} new_snaps={mon_out.snapshots_created} "
                f"dups={mon_out.duplicates_skipped} blocked/failed={mon_out.blocked_or_failed} "
                f"total_db_snaps={len(all_snaps)}"
            )

            # 5. Analyze Snapshots
            an_uc = AnalyzeSnapshotsUseCase(
                crepo, frepo, irepo, srepo, snrepo, sigrepo, embedder, llm_router
            )
            an_out = await an_uc.execute(company.id, limit=25)
            all_sigs = await sigrepo.list_by_company(company.id, limit=100)
            print(
                f"Analysis: processed={an_out.snapshots_processed} created_signals={an_out.signals_created} "
                f"total_db_signals={len(all_sigs)}"
            )

            # 6. Generate Brief & Export to /samples
            brief_uc = GenerateMondayBriefUseCase(
                crepo, frepo, irepo, sigrepo, brepo, arepo, llm_router
            )
            brief, brief_items = await brief_uc.execute(company.id)
            valid_sig_ids = {s.id for s in all_sigs}
            all_linked = all(it.signal_id in valid_sig_ids for it in brief_items)
            print(
                f"Brief: id={brief.id} items={len(brief_items)} appendix={len(brief.source_appendix)} "
                f"all_linked_to_db_signals={all_linked} model={brief.llm_provider}/{brief.llm_model}"
            )

            samples_dir = Path(__file__).resolve().parents[2] / "samples"
            samples_dir.mkdir(parents=True, exist_ok=True)
            fresh_company = await crepo.get_by_id(company.id)
            assert fresh_company is not None
            (samples_dir / f"{out_prefix}_brief.html").write_text(
                render_brief_html(fresh_company, brief), encoding="utf-8"
            )
            (samples_dir / f"{out_prefix}_brief.txt").write_text(
                render_brief_email_text(fresh_company, brief), encoding="utf-8"
            )
            (samples_dir / f"{out_prefix}_brief.pdf").write_bytes(
                render_brief_pdf(fresh_company, brief)
            )

            elapsed = round(time.perf_counter() - t0, 2)
            summary = {
                "company_id": str(company.id),
                "name": name,
                "url": url,
                "industry": res_out.company.industry,
                "verified_facts": v_cnt,
                "assumptions": a_cnt,
                "interview_questions": questions_log,
                "candidates_scanned": disc_out.candidates_scanned,
                "approved_sources": len(approved_sources),
                "competitors_found": disc_out.competitors_found,
                "restricted_sources": disc_out.restricted_count,
                "snapshots_total": len(all_snaps),
                "signals_total": len(all_sigs),
                "brief_id": str(brief.id),
                "brief_items_count": len(brief_items),
                "brief_appendix_count": len(brief.source_appendix),
                "all_brief_claims_linked_to_db": all_linked,
                "brief_model": f"{brief.llm_provider}/{brief.llm_model}",
                "duration_seconds": elapsed,
            }
            (samples_dir / f"{out_prefix}_run_summary.json").write_text(
                json.dumps(summary, indent=2), encoding="utf-8"
            )
            return summary
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--name", required=True)
    parser.add_argument("--url", required=True)
    parser.add_argument("--out-prefix", required=True)
    parser.add_argument("--turns", type=int, default=10)
    parser.add_argument("--skip-turn", type=int, default=4)
    parser.add_argument("--edit-turn-1", default=None)
    args = parser.parse_args()

    out = asyncio.run(
        run_company_pipeline(
            name=args.name,
            url=args.url,
            out_prefix=args.out_prefix,
            turns_target=args.turns,
            skip_turn=args.skip_turn if args.skip_turn > 0 else None,
            edit_turn_1=args.edit_turn_1,
        )
    )
    print("\nSUMMARY:", json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
