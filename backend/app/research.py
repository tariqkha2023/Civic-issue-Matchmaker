"""Explicit research jobs for the real Discover API. Collection never calls AI."""

import argparse
import asyncio
import json
import math
import os
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import AsyncExitStack
from itertools import islice, zip_longest
from types import SimpleNamespace

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.discovery_context import reviewed_context
from app.enrichment import (
    INPUT_CEILING,
    MAX_OUTPUT_TOKENS,
    MODEL,
    OUTPUT_CEILING,
    extract,
    extraction_headers,
    extraction_payload,
    parse_extraction,
    project_context,
)
from app.github_sync import acquire, release
from app.migrations import migrate
from app.research_collect import CollectionError, Collector, ParallelCollector
from app.research_evidence import (
    EVIDENCE_REVISION,
    ReferencedResearch,
    ResearchValidationError,
    evidence_payload,
    resolve_references,
)
from app.research_schema import (
    RESULT_VERSION,
    SYSTEM_PROMPT,
    VERSION,
    digest,
    source_hash,
)
from app.store import (
    IssueResearch,
    JobLease,
    Repository,
    ResearchDocument,
    ResearchRun,
    SourceSettings,
    Task,
    engine,
)

BULK_OUTPUT_CEILING = 0.85
RETRYABLE_PROVIDER_DIAGNOSTICS = {"provider_error", "invalid_provider_response"}


def retryable_attempt(data):
    categories = {entry.get("category") for entry in data.get("diagnostics", ())}
    return bool(categories & RETRYABLE_PROVIDER_DIAGNOSTICS) or (
        "missing_original_issue_evidence" in categories
        and data.get("attempt_evidence_revision") != EVIDENCE_REVISION
        and data.get("status") == "rejected"
    )


def compact_evidence_labels(payload):
    """Keep retry labels short, then translate to snapshot-bound evidence IDs."""
    message = payload["messages"][1]
    content = json.loads(message["content"])
    references = {}
    for index, passage in enumerate(content["evidence"], start=1):
        label = f"P{index}"
        references[label] = passage["id"]
        passage["id"] = label
    message["content"] = json.dumps(content, ensure_ascii=False)
    return references


def restore_evidence_labels(raw, references):
    try:
        value = json.loads(raw)
    except json.JSONDecodeError:
        return raw
    if not isinstance(value, dict):
        return raw
    for field in value.values():
        entries = field if isinstance(field, list) else [field]
        for entry in entries:
            if isinstance(entry, dict) and isinstance(entry.get("evidence_ids"), list):
                entry["evidence_ids"] = [
                    references.get(label, "") if isinstance(label, str) else label
                    for label in entry["evidence_ids"]
                ]
    return json.dumps(value, ensure_ascii=False)


def reservation(bundle, output_ceiling=OUTPUT_CEILING):
    return (
        (
            len(json.dumps(evidence_payload(bundle), ensure_ascii=False).encode())
            + len(SYSTEM_PROMPT.encode())
            + len(json.dumps(ReferencedResearch.model_json_schema()).encode())
            + 2000
        )
        * INPUT_CEILING
        + MAX_OUTPUT_TOKENS * output_ceiling
    ) / 1e6


def run(
    mode,
    limit=20,
    budget=0,
    task_ids=None,
    refresh=False,
    db_engine=engine,
    transport=None,
    concurrency=1,
    retry_validation=False,
):
    if mode not in {"collect", "interpret"} or not 1 <= limit <= 1000:
        raise ValueError("Use collect/interpret with limit 1..1000")
    if mode == "interpret" and (not math.isfinite(budget) or not 0.001 <= budget):
        raise ValueError("Interpretation requires an explicit finite budget of at least $0.001")
    if not 1 <= concurrency <= (32 if mode == "collect" else 600):
        raise ValueError("Concurrency must be 1–32 for collection or 1–600 for interpretation")
    if retry_validation and (mode != "interpret" or not task_ids):
        raise ValueError("Retrying validation requires explicit interpretation task IDs")
    key = os.getenv("OPENROUTER_API_KEY", "").strip() if mode == "interpret" else ""
    if mode == "interpret" and not key:
        raise ValueError(
            "Set OPENROUTER_API_KEY before explicitly running interpretation"
        )
    migrate(db_engine)
    stats = {
        "mode": mode,
        "attempted": 0,
        "collected": 0,
        "accepted": 0,
        "rejected": 0,
        "skipped": 0,
        "cost_upper_estimate": 0.0,
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "reported_cost": 0.0,
        "discarded_fields": 0,
    }
    with (
        Session(db_engine) as db,
        httpx.Client(
            timeout=30,
            limits=httpx.Limits(max_connections=concurrency, max_keepalive_connections=concurrency),
            transport=transport,
            trust_env=False,
        ) as client,
        ThreadPoolExecutor(max_workers=concurrency) as executor,
    ):
        if not acquire(db, "context-research"):
            raise RuntimeError("Another research job is running")
        ledger = ResearchRun(
            fields={
                "kind": "context_research",
                "version": VERSION,
                "interpretation_version": RESULT_VERSION,
                "started_at": time.time(),
                "status": "running",
                "budget": budget,
            }
        )
        db.add(ledger)
        db.commit()
        status = "finished"
        outcomes = []
        try:
            stmt = (
                select(Task, Repository)
                .join(Repository)
                .where(
                    Repository.source == "github",
                    Repository.enabled.is_(True),
                    Task.status == "open",
                )
                .order_by(Task.id.desc())
            )
            if task_ids:
                stmt = stmt.where(Task.id.in_(task_ids))
            from app.store import ResearchControl

            controls = {
                r.task_id: r.fields for r in db.scalars(select(ResearchControl))
            }
            groups = {}
            for task, repo in db.execute(stmt):
                if (
                    not task_ids
                    and reviewed_context(task)
                    and controls.get(task.id, {}).get("state") != "requested"
                ):
                    stats["skipped"] += 1
                    continue
                groups.setdefault(repo.id, []).append((task, repo))
            parallel_collection = mode == "collect" and concurrency > 1
            if parallel_collection:
                cached_docs = {row.url: row.fields for row in db.scalars(select(ResearchDocument))}
                collector = ParallelCollector(client, cached_docs.copy(), refresh)
            else:
                collector = Collector(db, client, refresh)

            def eligible():
                nonlocal status
                for pair in (pair for group in zip_longest(*groups.values()) for pair in group):
                    if pair is None:
                        continue
                    task, repo = pair
                    settings = db.get(SourceSettings, repo.id)
                    project = project_context(settings.fields) if settings else {}
                    row = db.get(IssueResearch, task.id)
                    data = row.fields if row else {}
                    request_id = controls.get(task.id, {}).get("request_id")
                    bundle = data.get("bundle", {})
                    fresh = (
                        bundle.get("version") == VERSION
                        and bundle.get("source_hash") == source_hash(task, project)
                        and bundle.get("expires_at", 0) > time.time()
                    )
                    if mode == "collect" and fresh and not refresh:
                        stats["skipped"] += 1
                        continue
                    if mode == "interpret" and (
                        not fresh
                        or (
                            data.get("attempt_hash") == digest(bundle)
                            and data.get("attempt_model", data.get("model")) == MODEL
                            and data.get("attempt_version") == RESULT_VERSION
                            and data.get("attempt_request_id") == request_id
                            and not retryable_attempt(data)
                            and not (retry_validation and data.get("status") == "rejected")
                        )
                    ):
                        stats["skipped"] += 1
                        continue
                    if stats["attempted"] >= limit:
                        break
                    reserve = (
                        reservation(
                            bundle,
                            output_ceiling=BULK_OUTPUT_CEILING if concurrency >= 100 else OUTPUT_CEILING,
                        )
                        if mode == "interpret"
                        else 0
                    )
                    if (
                        stats["cost_upper_estimate"] + reserve > budget
                        and mode == "interpret"
                    ):
                        status = "budget_limit"
                        break
                    stats["attempted"] += 1
                    stats["cost_upper_estimate"] += reserve
                    yield task, repo, settings, row, data, request_id, bundle, reserve, project

            def fetch(bundle):
                usage = {}
                try:
                    raw, _ = extract(None, key, client, research_bundle=bundle, usage_out=usage)
                except (RuntimeError, httpx.HTTPError):
                    return None, usage, [{"field": "response", "category": "provider_error"}]
                except (ValueError, KeyError, TypeError, IndexError, AttributeError):
                    return None, usage, [{"field": "response", "category": "invalid_provider_response"}]
                return raw, usage, []

            def fetch_sources(item):
                task, repo, _, _, _, _, _, _, project = item
                snapshot = SimpleNamespace(
                    url=task.url, title=task.title, description=task.description, labels=task.labels
                )
                return executor.submit(collector.collect, snapshot, repo.path, project)

            async def request_async(async_client, bundle):
                usage = {}
                response = None
                references = None
                try:
                    payload = extraction_payload(None, bundle)
                    # Let the router balance large batches across healthy endpoints.
                    payload["provider"].pop("sort")
                    payload["provider"]["max_price"]["completion"] = BULK_OUTPUT_CEILING
                    if retry_validation:
                        references = compact_evidence_labels(payload)
                        payload["messages"][0]["content"] += (
                            "\nFor this retry, first select an evidence item explicitly marked "
                            "original_issue for summary, and a relevant item from a different "
                            "source for background. Copy the full evidence ID from each selected "
                            "item exactly, without abbreviating it. Leave unsupported fields null."
                        )
                    response = await async_client.post(
                        "https://openrouter.ai/api/v1/chat/completions",
                        headers=extraction_headers(key),
                        json=payload,
                    )
                    raw, _ = parse_extraction(response, usage)
                    if references:
                        raw = restore_evidence_labels(raw, references)
                except (RuntimeError, httpx.HTTPError) as error:
                    code = response.status_code if response is not None else None
                    diagnostic = {"field": "response", "category": "provider_error"}
                    if code:
                        diagnostic["http_status"] = code
                    else:
                        diagnostic["transport_error"] = type(error).__name__
                    return None, usage, [diagnostic]
                except (ValueError, KeyError, TypeError, IndexError, AttributeError):
                    return None, usage, [{"field": "response", "category": "invalid_provider_response"}]
                return raw, usage, []

            async def async_work(candidates):
                # Pace admissions to keep a bulk wave from opening hundreds of
                # simultaneous TLS connections before earlier requests can respond.
                async def paced_request(async_client, bundle, delay):
                    await asyncio.sleep(delay)
                    return await request_async(async_client, bundle)

                async with AsyncExitStack() as stack:
                    clients = [
                        await stack.enter_async_context(httpx.AsyncClient(
                            http2=True,
                            timeout=httpx.Timeout(150, connect=20),
                            limits=httpx.Limits(max_connections=8, max_keepalive_connections=8),
                            transport=transport,
                            trust_env=False,
                        ))
                        for _ in range(8 if transport is None else 1)
                    ]
                    client_index = 0
                    pending = {}
                    next_admission = 0.0
                    event_loop = asyncio.get_running_loop()
                    while status == "finished" or pending:
                        if status == "finished":
                            batch = list(islice(candidates, concurrency - len(pending)))
                            if batch:
                                ledger.fields = {**ledger.fields, **stats}
                                db.get(JobLease, "context-research").expires_at = time.time() + 900
                                db.commit()
                                now = event_loop.time()
                                start = max(now, next_admission)
                                next_admission = start + len(batch) / 20
                                for index, item in enumerate(batch):
                                    delay = start - now + index / 20
                                    async_client = clients[client_index % len(clients)]
                                    client_index += 1
                                    pending[asyncio.create_task(
                                        paced_request(async_client, item[6], delay)
                                    )] = item
                        if not pending:
                            break
                        done, _ = await asyncio.wait(pending, return_when=asyncio.FIRST_COMPLETED)
                        for future in done:
                            yield pending.pop(future), future

            def work():
                candidates = eligible()
                if mode == "interpret" and concurrency >= 100:
                    stream = async_work(candidates)
                    with asyncio.Runner() as loop:
                        try:
                            while True:
                                yield loop.run(anext(stream))
                        except StopAsyncIteration:
                            return
                        finally:
                            loop.run(stream.aclose())
                if mode == "collect" and not parallel_collection:
                    for item in candidates:
                        yield item, None
                    return
                while status == "finished":
                    batch = list(islice(candidates, concurrency))
                    if not batch:
                        break
                    # Persist the whole wave's reservations before any request is sent.
                    ledger.fields = {**ledger.fields, **stats}
                    db.get(JobLease, "context-research").expires_at = time.time() + 900
                    db.commit()
                    if parallel_collection:
                        futures = {fetch_sources(item): item for item in batch}
                    else:
                        futures = {executor.submit(fetch, item[6]): item for item in batch}
                    for future in as_completed(futures):
                        yield futures[future], future

            for (task, repo, settings, row, data, request_id, bundle, reserve, project), future in work():
                if mode == "collect":
                    try:
                        bundle = (
                            future.result() if future else collector.collect(task, repo.path, project)
                        )
                    except (
                        CollectionError,
                        httpx.HTTPError,
                        ValueError,
                        TypeError,
                        KeyError,
                    ):
                        stats["rejected"] += 1
                        outcomes.append(
                            {
                                "task_id": task.id,
                                "status": "rejected",
                                "diagnostics": [
                                    {
                                        "field": "collection",
                                        "category": "collection_failed",
                                    }
                                ],
                            }
                        )
                        continue
                    if parallel_collection:
                        for source in bundle["sources"][1:]:
                            if cached_docs.get(source["url"]) is source and not refresh:
                                continue
                            document = db.get(ResearchDocument, source["url"])
                            if document is None:
                                document = ResearchDocument(url=source["url"])
                                db.add(document)
                            document.fields = source
                    if row is None:
                        row = IssueResearch(task_id=task.id)
                        db.add(row)
                    # Keep the old result for audit, but its hash no longer matches.
                    row.fields = {
                        **data,
                        "bundle": bundle,
                        "collection_status": "collected",
                    }
                    stats["collected"] += 1
                else:
                    raw, usage, diagnostics = future.result()
                    outcome = "rejected"
                    if diagnostics:
                        status = "provider_error"
                        result = None
                    else:
                        try:
                            result, diagnostics = resolve_references(
                                json.loads(raw), bundle
                            )
                        except json.JSONDecodeError:
                            result = None
                            diagnostics = [
                                {"field": "response", "category": "invalid_json"}
                            ]
                        except ResearchValidationError as error:
                            result = None
                            diagnostics = error.diagnostics
                        except (ValueError, TypeError, KeyError):
                            result = None
                            diagnostics = [
                                {
                                    "field": "response",
                                    "category": "invalid_structure",
                                }
                            ]
                    if result is not None:
                        db.refresh(task)
                        if settings:
                            db.refresh(settings)
                        current_project = (
                            project_context(settings.fields) if settings else {}
                        )
                        if bundle["source_hash"] != source_hash(
                            task, current_project
                        ):
                            result = None
                            diagnostics.append(
                                {"field": "bundle", "category": "source_changed"}
                            )
                    if result is None:
                        row.fields = {
                            **data,
                            "attempt_hash": digest(bundle),
                            "attempt_version": RESULT_VERSION,
                            "attempt_request_id": request_id,
                            "status": "rejected",
                        }
                        stats["rejected"] += 1
                    else:
                        history = list(data.get("result_history", []))
                        if "result" in data:
                            history.append(
                                {
                                    key: data.get(key)
                                    for key in (
                                        "result",
                                        "result_hash",
                                        "result_version",
                                        "model",
                                        "generated_at",
                                        "request_id",
                                        "bundle",
                                    )
                                }
                            )
                        row.fields = {
                            **data,
                            "result_history": history,
                            "result": result,
                            "result_hash": digest(bundle),
                            "result_version": RESULT_VERSION,
                            "attempt_hash": digest(bundle),
                            "attempt_version": RESULT_VERSION,
                            "attempt_request_id": request_id,
                            "status": "accepted",
                            "model": MODEL,
                            "generated_at": time.time(),
                            "request_id": request_id,
                        }
                        stats["accepted"] += 1
                        outcome = "accepted"
                        stats["discarded_fields"] += len(diagnostics)
                    attempt = {
                        "task_id": task.id,
                        "status": outcome,
                        "version": RESULT_VERSION,
                        "bundle_hash": digest(bundle),
                        "time": time.time(),
                        "diagnostics": diagnostics,
                        "usage": usage,
                        "cost_upper_estimate": reserve,
                    }
                    row.fields = {
                        **row.fields,
                        "diagnostics": diagnostics,
                        "attempt_model": MODEL,
                        "attempt_evidence_revision": EVIDENCE_REVISION,
                        "attempts": [*data.get("attempts", []), attempt],
                    }
                    outcomes.append(attempt)
                    stats["prompt_tokens"] += usage.get("prompt_tokens", 0)
                    stats["completion_tokens"] += usage.get("completion_tokens", 0)
                    stats["reported_cost"] += usage.get("cost", 0)
                ledger.fields = {**ledger.fields, **stats}
                db.get(JobLease, "context-research").expires_at = time.time() + 900
                db.commit()
                print(
                    f"Issue {task.id}: {mode} "
                    + (outcome if mode == "interpret" else "saved"),
                    flush=True,
                )
        except (KeyboardInterrupt, SystemExit):
            status = "interrupted"
            raise
        except Exception:
            status = "failed"
            raise
        finally:
            db.rollback()
            ledger = db.get(ResearchRun, ledger.id)
            if mode == "interpret":
                provider_failures = [
                    diagnostic
                    for outcome in outcomes
                    for diagnostic in outcome.get("diagnostics", ())
                    if diagnostic["category"] in RETRYABLE_PROVIDER_DIAGNOSTICS
                ]
                stats["provider_failures"] = len(provider_failures)
                stats["provider_http_statuses"] = sorted({
                    item["http_status"] for item in provider_failures if item.get("http_status")
                })
            ledger.fields = {
                **ledger.fields,
                **stats,
                "status": status,
                "finished_at": time.time(),
                "outcomes": outcomes,
            }
            db.commit()
            release(db, "context-research")
    return {**stats, "status": status}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["collect", "interpret"])
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--task-id", type=int, action="append")
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="Refresh source collection and permit a new interpretation",
    )
    parser.add_argument(
        "--budget",
        type=float,
        default=0,
        help="Required spending ceiling for paid interpretation",
    )
    parser.add_argument("--concurrency", type=int, default=1, help="Parallel requests (1–32 for collection or 1–600 for interpretation)")
    args = parser.parse_args()
    if args.refresh and args.mode != "collect":
        parser.error("Use --refresh with collect before retrying interpretation")
    try:
        print(
            json.dumps(
                run(args.mode, args.limit, args.budget, args.task_id, args.refresh, concurrency=args.concurrency)
            )
        )
    except (RuntimeError, ValueError, httpx.HTTPError):
        raise SystemExit(
            "Research stopped. Check mode, budget, provider availability and key configuration. Saved results are preserved."
        )


if __name__ == "__main__":
    main()
