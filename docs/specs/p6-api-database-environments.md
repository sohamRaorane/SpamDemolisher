# Phase 6: Temporary API and database test environments

## Problem

SpecOracle currently checks a narrow class of Python function behavior. Tasks whose requirements depend on an API response or database state need disposable, repeatable environments so generated checks can verify behavior without reaching production systems or leaking state between runs.

## Users

Small Python teams using pytest and GitHub who need ticket-based checks for API and database behavior.

## In scope

- Add a bounded first API adapter for in-process Python WSGI applications, with request, response, and error cases defined by a structured plan.
- Add a SQLite adapter backed by a fresh temporary database, synthetic records, and deterministic setup for each check.
- Run adapter checks inside the existing restricted Docker sandbox. Keep external networking and credentials unavailable.
- Report adapter outcomes as evidence, including unsupported setup, setup/teardown errors, timeouts, and known-bug reproduction.
- Prove isolation by showing that state written in one run is absent from a subsequent run.
- Add a known-good fixture and a labeled bug fixture for each adapter. Each adapter must pass the good fixture and catch its labeled bug.
- Preserve the existing Python function workflow and its result semantics.

## Out of scope

- Claiming support for all APIs, frameworks, databases, or languages.
- Live external services, production endpoints, hosted databases, or credentials.
- Starting network listeners or relaxing the existing sandbox network boundary.
- PostgreSQL, MySQL, async frameworks, Java, billing, GitHub publishing changes, or a new dependency.
- Changing existing milestone `passes` fields, merging, or publishing.

## Design

Use the existing extraction, structured-plan validation, sandbox execution, and evidence-reporting boundaries. Introduce explicit adapter contracts rather than embedding a single demo's behavior. The initial API adapter invokes a WSGI application through an in-process test harness, without opening a socket. The database adapter creates a uniquely named SQLite database in temporary storage, initializes it from approved synthetic setup, and removes it after success, failure, or timeout cleanup. Both adapters receive only allowlisted task and public-interface data. Adapter or fixture setup failures produce incomplete evidence and a nonzero check result.

Keep adapter-specific inputs and expected observations versioned and validated. Do not silently fall back to the existing function adapter when an API or database plan is unsupported. A plan that requests unsupported behavior must identify the unsupported portion and cannot report PASS.

## Failure cases

- Invalid or unsupported adapter plan: reject it before execution and report NOT CHECKED or INCOMPLETE with a clear reason.
- API setup, import, request, or response handling fails: preserve available evidence and do not report PASS.
- Database initialization or migration fails: report incomplete setup and clean up temporary files.
- A run times out or is interrupted: enforce sandbox limits and clean up the temporary database.
- One run's state appears in a later run: fail the isolation acceptance test.
- Known-bug fixture is not caught: fail that adapter's acceptance gate.
- External service access is attempted: the sandbox blocks it; report the check as incomplete or failed according to existing result semantics.

## Acceptance criteria

- [ ] The WSGI API adapter passes its known-good fixture and catches its labeled response bug with reproducible evidence.
- [ ] The SQLite adapter passes its known-good fixture and catches its labeled database bug with reproducible evidence.
- [ ] Two separate SQLite runs cannot observe each other's writes, including when the first run fails or times out.
- [ ] Invalid plans, unsupported setups, setup errors, test errors, and timeouts never produce PASS.
- [ ] Adapter checks run within the existing Docker security boundary, with no external network or credentials.
- [ ] Existing Python checks remain compatible; focused tests, the full suite, lint, formatting, types, and compile checks pass.
- [ ] A fresh independent review finds no serious issue, and the handoff records exact commands, exits, skips, image, and evidence paths.

## Approval status

Approved by the user on 2026-12-26. Scope: one in-process WSGI API adapter and one disposable SQLite adapter, with no new dependencies or external services.
