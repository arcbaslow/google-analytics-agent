# AGENTS.md

Instructions for agents working with `google-analytics-agent`. Claude Code and Gemini CLI import this
file from `CLAUDE.md` and `GEMINI.md`.

## What this project is

A multi-agent toolkit for Google Analytics 4. The interface is the Python scripts under `scripts/`,
which call the GA4 Data and Admin APIs and work the same on every runtime. `skills/` and `agents/` are
Claude Code sugar over them.

- [docs/COMMANDS.md](docs/COMMANDS.md): every command, read and write. `--help` lists all flags.
- [docs/BEHAVIOR.md](docs/BEHAVIOR.md): limits, caching, PII, and what each check does not prove. Read
  the matching section before interpreting a result or changing an adapter.

## Authentication (do this first)

The user authenticates once via gcloud Application Default Credentials. Never ask for a Cloud OAuth
client unless they cannot install gcloud.

```
python scripts/ga4_auth.py --check          # verify creds resolve
python scripts/ga4_auth.py --adc            # print the gcloud command if not authed
python scripts/ga4_auth.py --adc --write    # same, with analytics.edit
python scripts/ga4_auth.py --properties     # list accessible properties
```

If `--check` fails, show the output of `--adc` (`--adc --write` for `events-edit`, `audiences`,
`custom-defs` and `key-events`) and stop until the user has run it.

## Analysis

1. `ga4_context.py --property X --analyze --json` profiles the live site (vertical, platform,
   sitemap) and caches it for the other checks.
2. Broad audit: `ga4_audit.py`. It runs context, then quality and property, then events, then funnel,
   key events and segments in parallel, and attribution only when key events exist.
3. Targeted question: call the one matching script, with `--json` where supported or `--format json`
   for the audit and saved reports.
4. Render with `ga4_report.py --format md` and finish with a prioritized action plan: Critical > High
   > Medium > Low.

A finding with a comparable number carries `metric` and `metric_value`, so the reporter can add the
benchmark band:

```json
{"severity": "High", "title": "...", "detail": "...",
 "metric": "direct_share", "metric_value": 0.42}
```

Funnels take an ordered list, `--steps event1,event2,...`. Without it the CLI uses the e-commerce
preset (`view_item -> add_to_cart -> begin_checkout -> add_payment_info -> purchase`).

## Reading results

- `complete: false` is a cut, not a total. A failed or `unsupported` check is not an empty
  configuration or a healthy one.
- Benchmarks are `unverified_heuristic`: never evidence of industry performance, never the only
  reason for a severity.
- Admin settings do not prove event consent, and positive revenue does not prove complete tagging.
- `ga4_bigquery.py --execute` can cost money and needs the user's explicit authorization. The default
  only estimates.

## Writes

1. Find the smallest change that satisfies the ask and show the resolved JSON.
2. In a terminal `ga4_admin.py` prints the proposal and asks `y/N` per operation. There is no bypass
   flag: never pipe an answer or chain writes.
3. Over MCP, save related writes in one `propose_admin_write` proposal and leave approval to the owner.
   Never approve it or open the approvals page; `confirm=true` does not approve anything.
4. Report the resource name the API returns.

## Style

- No marketing copy or emoji in output or commits.
- Short imperative commit messages, sentence case acceptable. No `feat:` / `fix:` / `chore:`
  prefixes, no `Co-Authored-By:` trailers, no `Generated with...` footers.
- Don't frame the tool around one industry: a funnel is any ordered list of GA4 events.
