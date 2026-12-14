# Changelog

## Unreleased

### Changed

- Breaking for plugin users: the plugin ships one skill, `ga4`. The separate `ga4-*` skills are now files under `skills/ga4/commands/`, so direct commands such as `/ga4-audit` are gone; use `/ga4 audit`.

- `AGENTS.md` is a short shared guide that `CLAUDE.md` and `GEMINI.md` import. The command tables moved to `docs/COMMANDS.md` and the behaviour notes to `docs/BEHAVIOR.md`.

- MCP read tools carry `readOnlyHint: true`, so hosts can tell them from the write tools. Needs `mcp>=1.7`.

- MCP report tools return 200 rows by default instead of 10000; the CLI keeps 10000. MCP `report` takes `limit` and orders rows by its first metric, descending, unless a date dimension is present: then date dimensions move first and rows come in date order.

- Support MCP SDK 2.x (`MCPServer`) as well as 1.x (`FastMCP`); the MCP dependency range is now `mcp>=1.2,<3`.

- Measure production-only coverage at the existing 93% CI floor, with real SDK request contracts for all 15 Admin writers and offline SQL semantics tests.

### Added

- Let one Admin proposal carry 1-10 operations and let the owner approve it on the connector's approvals page through `ga4_approval.approve_by_host`, which is not an MCP tool. `pending()` lists open proposals for that page; `propose_admin_write` returns `approval_url` when the host sets `ga4_mcp.APPROVAL_URL`. Operations run in order, stop at the first failure and record a per-operation outcome. The terminal path asks `y/N` per operation; agents still never approve.

- Build offline audience proposals for event participation, a same-event numeric threshold, or an ordered event sequence; creation retains the existing y/N gate.

- Read annotations and property-scoped configuration history for explicit dates, with bounded pagination and private actor/snapshot fields omitted.

- Read uncached realtime reports and same-property group/date comparisons, preserving quota, completeness and comparison columns.

- Add optional BigQuery aggregate evidence for parameter coverage, consent, observed freshness and sequential funnels, with dry-run defaults, byte caps and no individual exports.

- Add bounded alpha advertising conversion reports and conversion-action metadata, with attribution-model selection, explicit dates and Advertising section verification.

- Prepare expiring Admin proposals through MCP for one-use terminal approval bound to the exact arguments and digest. Preserve the y/N gate and expose outcome receipts without adding an MCP execute tool.

- Read user-provided-data settings and report consent evidence gaps through CLI and MCP, with optional-client support and explicit false values.

- Bound read retries and requests across audit workers and Admin pagination; expose scrubbed auth, permission, quota and request-budget errors.

- Bound report pagination and expose incomplete results; apply validated saved-report filters, ordering, limits, dates and default formats.

- Discover report fields with `ga4_data.py --metadata` and MCP `report_metadata`; inspect Core compatibility with `--check-compatibility --metrics ...` and MCP `check_compatibility`. Metadata is cached and invalidated after relevant Admin writes; compatibility reads are explicit and uncached. Data CLI actions are mutually exclusive.

- Read reporting identity with `ga4_admin.py --reporting-identity` and MCP `reporting_identity`, including caching, scrubbing and an explicit unsupported result for older clients.

### Fixed

- Legacy OAuth credentials saved with only a refresh token no longer fail with `KeyError: 'token'`; the first call fetches an access token and stores it.

- Preserve official saved-comparison resource IDs in scrubbed metadata and reports so long IDs remain usable.

- Preserve rendered CSV line endings when saving reports on Windows, preventing blank rows from double newline translation.

- Apply the read retry and request budget to account/property discovery, including subsequent account-summary pages.

- Pin website-context connections to validated public socket addresses, preserve HTTPS hostname verification, and disable proxy redirection to close the DNS validation/connection race.

- Apply Standard/360 custom key-event limits without counting default events. Reject missing or unknown edit scopes and stop inventing consented scopes in legacy OAuth.

- Isolate cached reads by credential identity and scopes; invalidate all property queries after writes and prevent stale concurrent refills. Expire context after 24 hours and add cleanup of expired toolkit cache files.

- Parse numbered funnel steps and API totals correctly. Retain missing steps unless --drop-missing is requested; post-payment diagnostics no longer remove steps.

- Return unknown parameter coverage for aggregate metrics and use session key-event rates in segment audits.

- Require Data 0.18.16 for sampling metadata and Admin 0.23.0 for event-edit rules and key events. Use explicit beta clients and matching types for supported Admin calls, retaining alpha for alpha-only methods. Test minimum and current clients in CI; reporting identity remains optional below Admin 0.25.0.

- Tolerate subsecond filesystem clock skew when checking fresh cache entries on Windows; retain the 15-minute expiry and reject timestamps more than one second in the future.

- Label benchmark bands and report comparisons as unverified heuristics; preserve existing numbers and legacy band names. Correct deprecated API names, unsupported wrapper options, quota advice and report defaults. Use a property-neutral HTML report title.

- Mark failed or empty quality checks as incomplete instead of high confidence, preserve zero sampling rates, and expose available response thresholding, restrictions, empty reasons and truncation details.

- Validate each website redirect before following it, preventing context fetches from following a public URL into a private network or non-HTTP(S) target.

- Read retention from its own Admin resource and recognize serialized web streams for enhanced measurement. Report data filters and Search Console links as unsupported manual checks instead of calling nonexistent API methods.

- Replace cache files atomically, tolerate unreadable/corrupt entries, reuse empty results, avoid caching API errors and keep report column order in cache keys. Warn and bypass the entry in the current process when disk invalidation fails after a write.

- Scrub Admin, cache, context, rendered report, MCP and CLI error responses. Cover sensitive camelCase/custom-dimension identifiers and encoded email addresses while preserving numeric metrics and GA resource names. Saved-segment reports now use one cached, scrubbed Data API request.

- Require an interactive `y/N` after a printed proposal for every Admin write, including direct Python calls. Refuse piped input and ambiguous CLI actions. MCP previews remain available, but `confirm=true` cannot replace terminal approval.

## [0.5.3] - 2026-09-11

### Fixed

- Admin writes did not invalidate the 15-minute read cache, so a read after a write returned the pre-write state until the TTL ran out, including through the MCP `key_events` and `custom_defs` tools. `create_key_event` and `delete_key_event` now drop the cached `list_key_events`; creating or archiving a custom dimension or metric drops the cached `list_custom_defs`. The new `ga4_utils.cache_invalidate` removes one entry by its key parts. Event rule and audience reads are not cached and were not affected.
- `create_key_event` checked the 30-key-event limit against the cached list, which could predate a delete and reject a create that fits. It now counts against the live list.

## [0.5.2] - 2026-09-08

### Added

- Distinct SVG banner and project icon, linked CI/release badges, and a screenshot of real output generated from synthetic fixtures.
- Reproducible offline examples, release notes, maintainer release instructions and a verification record.

### Changed

- Constrained the MCP optional and development dependencies to SDK 1.x: the server imports `FastMCP`, which SDK 2.x no longer provides.
- Reorganized README around installation, first run, example output, supported capabilities and the actual CI checks.
- Corrected installation and capability claims, with explicit distinctions between agent workflows, direct CLI operations and optional integrations.

## 0.5.1 - 2026-08-14
- `.claude-plugin/plugin.json` still read `0.3.0` while `pyproject.toml`
  and the changelog were at `0.5.0`. Fixed, and
  `scripts/test_version_consistency.py` now asserts all three agree so
  it cannot drift again. `check_release_version.py` only runs at release
  time and only compares the tag against pyproject, so it never caught
  this.
- The ruff lint selection is pinned explicitly rather than inherited
  from ruff's implicit default, which changes between releases and would
  otherwise turn a ruff upgrade into a red CI run.
- README: version badge and a link to the sibling toolkits.

## 0.5.0

- Replace the deterministic audit's segments stub with a real `ga4-segments`
  agent: per-cohort conversion-rate breakdowns across `deviceCategory`,
  `newVsReturning`, and `sessionDefaultChannelGroup`, flagging cohorts that
  convert materially below the property average (benchmarked), with an
  engagement-rate fallback when no key events are configured, plus evaluation
  of saved segment filters. The agent never raises out to the orchestrator.
- Centralize filter building in `ga4_data.build_dimension_filter` and let
  `run_report` apply a prebuilt `filter_dict` (used by the segments agent for
  saved segments; `ga4_definitions.build_filter_from_definition` now delegates).
- Cover the CLI entry points (`main()` dispatch) of every script. Coverage is
  now ~95% and the CI floor is raised to 93%.

## 0.4.2

- Fix the Admin API write path: `_dict_to_proto` called
  `json_format.ParseDict` directly on a proto-plus message, which raises
  `AttributeError: Unknown field ... DESCRIPTOR`. Every definition-loading
  write (`create_event_edit_rule`, `update_event_edit_rule`,
  `create_event_create_rule`, `create_audience`, `update_audience_metadata`)
  failed at runtime. Parse into the underlying protobuf via `proto_cls.pb()`
  and wrap the result; camelCase/snake_case input and unknown-field tolerance
  are preserved.
- Fix the same proto-plus `ParseDict` defect in
  `ga4_definitions.build_filter_from_definition`: applying a saved segment
  whose filter is a raw Data API `FilterExpression` (rather than the shorthand
  field/op/value shape) to a custom report run raised the same
  `DESCRIPTOR` error.
- Add offline integration tests that replay recorded API payloads through the
  real client code with only the gRPC client mocked: the Data API read path
  (`run_report` / `run_funnel_report`), the audit orchestrator end-to-end
  against healthy and problem scenarios, and the Admin API write path through
  the real proto-plus round-trip. The write-path tests cover the regression
  above.
- Cover the MCP server's dry-run/confirm contract for every write tool: a
  write tool must make no Admin API call without `confirm=true`, and must
  dispatch to the right adapter when confirmed.
- Add coverage for the event parameter-coverage validator
  (`ga4_events.event_params_coverage`) and the saved-report runner
  (`ga4_definitions.run_report_def` format dispatch, segment application, and
  filter building).
- Add coverage for the auth resolver (`ga4_auth`): ADC source tagging, token
  expiry math, legacy-credential IO and refresh, the OAuth fallback, quota
  project setting, `check_auth`, and `list_properties`.
- Add coverage for the Admin API read surfaces (`ga4_admin`): cache
  short-circuiting, the `list_key_events`/`list_conversion_events` fallback,
  enhanced-measurement attachment and error capture, per-call error wrapping,
  and platform-link aggregation.
- Add coverage for the site profiler (`ga4_context`): stream-URL extraction,
  the never-raising `_fetch` (HTTP/URL error branches), meta/JSON-LD extractor
  edges, summary building, and `analyze_website` branches (scheme-less URL,
  JSON-LD `@type` lists, sitemap fallback).
- Raise the CI coverage floor to 85% (total is now ~86%) and enable the
  `no_implicit_optional`, `warn_redundant_casts`, `warn_unused_ignores`, and
  `warn_unused_configs` mypy checks.

## 0.4.1

- Publish to PyPI as `google-analytics-agent` via an automated release
  workflow (`.github/workflows/release.yml`) using PyPI Trusted Publishing
  (OIDC, no stored token). A `release: published` event builds the sdist
  and wheel, runs `twine check`, and publishes from the `pypi` environment;
  `scripts/check_release_version.py` guards that the release tag matches the
  packaged version. A `workflow_dispatch` trigger provides a manual fallback.
- Widen the MCP server auth guard: expired or reauth-required credentials
  (`RefreshError`, and API errors whose message requests reauthentication)
  now surface as a structured `auth_required` response with a remediation
  hint instead of an unhandled exception.
- Report the installed package version in the MCP server handshake instead
  of the underlying SDK version.

## 0.4.0

- Add an MCP server (`scripts/ga4_mcp.py`, console entry point `ga4-mcp`)
  exposing 32 tools over stdio: the full read/analysis surface plus
  read-only admin reads and saved-definition tools. Write tools follow a
  dry-run-first contract - without `confirm=true` they return the exact
  change and make no API call.
- Package the project for distribution: console entry point, `[pdf]` and
  `[dev]` extras, and `uvx`/`pip install` support.
- Add CI and quality tooling: ruff lint + format check, mypy, and pytest
  with coverage across a Python 3.10–3.13 matrix; pre-commit config and
  Dependabot.
- Consolidate the `conversions`, `attribution`, `quality`, and `property`
  read commands into the `ga4` router (spawned directly, no separate skill
  directories). Every `/ga4 <command>` invocation is unchanged.

## 0.3.0

- Add `ga4-context` skill and `scripts/ga4_context.py`. Reads the
  property's web-stream URL, fetches the live site (homepage, robots.txt,
  sitemap.xml), infers vertical, platform, framework, SPA-vs-MPA, and
  page-type inventory. Result is cached under `~/.claude/ga4-context/`.
- Add `scripts/ga4_benchmarks.py` with p25/p50/p75 bands for nine
  verticals (ecommerce, saas, media, lead_gen, finance, travel,
  education, nonprofit, other) across ten metrics. `compare()` and
  `enrich_findings()` attach benchmark verdicts to any finding that
  declares a `metric` / `metric_value` pair.
- Add markdown audit renderer (`ga4_report.render_markdown`). Plain
  markdown, no emoji. Includes the property-context section and
  benchmark verdicts inline with findings.
- Add markdown output to custom-report runs (`--format md` on
  `ga4_definitions.py --run-report`).
- Add `scripts/ga4_audit.py` driver: one-command end-to-end audit from
  any runtime. Profiles the site, runs the analysis bundle (quality +
  events + funnel + conversions + property; conditional attribution),
  and renders the report.
- Add `examples/sample-audit.md` so users can see the output shape
  before running the tool.
- Update all skills and agents to consume the property context, emit
  benchmarkable findings, and surface the markdown report path.

## 0.2.0

- Rename project to `google-analytics-agent`.
- Add multi-runtime support: `AGENTS.md` (Codex), `GEMINI.md` (Gemini
  CLI), `CLAUDE.md` (Claude Code). Python adapters are the universal
  CLI; each runtime gets a thin instruction file.
- Switch default auth path to gcloud Application Default Credentials.
  Users no longer need to register their own OAuth client. Legacy
  client-secret flow kept as a documented fallback.
- Add Admin API write surfaces: EventEditRule / EventCreateRule CRUD
  with reorder, audiences CRUD, custom dimensions and metrics, key
  events (write side). All require the `analytics.edit` scope.
- Add `scripts/ga4_definitions.py` for local-stored segment filter
  expressions and custom report definitions under
  `~/.claude/ga4-definitions/`.
- Add single-report HTML and PDF renderers.
- Remove the prior e-commerce-and-KZ-market framing. Funnel steps are
  configurable; the e-commerce purchase funnel is one preset. The
  payment-gateway redirect-back heuristic is opt-in via
  `--check-postpayment`. PII deny-list and currency table broadened.
- Rename `ga4-ecomm-events` skill and agent to `ga4-events`.
- Rewrite `README.md` in plain technical tone (no marketing copy).
- Pin upper bounds on Python dependencies.

## 0.1.0

- Initial scaffold: GA4 Data API and Admin API wrappers, Python
  adapters under `scripts/`, specialist subagent definitions under
  `agents/`, slash-command skills under `skills/`. 15-minute disk
  cache, PII scrubber, sampling-aware confidence labels, HTML/PDF audit
  report.
- Funnel analysis built on `runFunnelReport` (v1alpha) with step
  validation, rate computation, and leakiest-step identification.
- Audit orchestrator with sequential gates and parallel fan-out.
