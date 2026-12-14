---
name: ga4
description: "Multi-agent toolkit for Google Analytics 4. Read side: data quality, funnel, segments, attribution, event taxonomy, key events, property configuration. Write side: edit events, manage audiences, custom dimensions and metrics, key events, saved segments, and saved custom reports. Talks to the Data API and Admin API; designed for properties without BigQuery export. Triggers on: ga4, google analytics, audit my analytics, funnel, drop-off, conversion rate, channel attribution, event tracking, data quality, audience, segment, custom report, custom dimension, key event, cohort, rename an event, which channel or device converts."
user-invokable: true
argument-hint: "[command] [property-id] [options]"
license: MIT
metadata:
  author: Dilshat Rakhimov
  version: "0.2.0"
  category: ga4
---

# GA4: Multi-Agent Toolkit

**Invocation:** `/ga4 $1 $2` where `$1` is the command and `$2` is the property ID or argument.

**Scripts:** Located at the plugin root `scripts/` directory.

Multi-agent toolkit for analyzing and managing Google Analytics 4
properties. The analysis side covers data quality, funnels, segments,
attribution, event taxonomy, key events, and property configuration. The
management side covers event rules, audiences, custom dimensions and
metrics, key events, saved segments, and saved custom reports. All work
runs against the Data API and Admin API; nothing depends on a BigQuery
export.

## Commands

`commands/…` means: read that file in this skill's directory and follow it. Load only the one you need.

| Command | What it does | How |
|---------|--------------|-----|
| `audit <id>` | Full audit with parallel agents, markdown by default | `commands/audit.md` |
| `context <id>` | Profile the live site: vertical, platform, framework, sitemap | `commands/context.md` |
| `funnel <id>` | Step-by-step drop-off; e-commerce preset available | `commands/funnel.md` |
| `segments <id>` | Funnel drop-off by cohort | `commands/segments.md` |
| `events <id>` | Event taxonomy and presence checks | `commands/events.md` |
| `conversions <id>` | Key events configuration audit | `ga4-conversions` agent, see below |
| `attribution <id>` | Channel attribution at each funnel step | `ga4-attribution` agent, see below |
| `quality <id>` | Data quality and confidence label | `ga4-quality` agent, see below |
| `property <id>` | Property configuration audit | `ga4-property` agent |
| `benchmarks [--vertical V]` | Bundled heuristic bands and their evidence status | `python scripts/ga4_benchmarks.py` |
| `segment-defs ...` | Save, list, delete reusable filters (local) | `commands/segment-defs.md` |
| `report ...` | Save, list, run custom Data API reports (local definitions) | `commands/custom-report.md` |
| `auth` / `properties` | Print the gcloud command / list properties | `python scripts/ga4_auth.py --adc` / `--properties` |

Writes, which need the `analytics.edit` scope and a `y/N` per operation:

| Command | What it does | How |
|---------|--------------|-----|
| `events-edit <id>` | Add, change, delete event edit and create rules | `commands/events-edit.md` |
| `audiences <id>` | Create, list, rename, archive audiences | `commands/audiences.md` |
| `custom-defs <id>` | Add or archive custom dimensions and metrics | `commands/custom-defs.md` |
| `key-events <id>` | Create or delete key events | `commands/key-events.md` |

For a question without a command, pick the row that answers it: "where do users drop off" is
`funnel`, "which channel converts best" is `attribution`, "is my data trustworthy" is `quality`,
"run a full analysis" is `audit`.

## Commands that go straight to an agent

Verify auth first in every case
(`python scripts/ga4_auth.py --check`).

- **quality**: spawn the `ga4-quality` agent. It emits a confidence label
  (High / Medium / Low / Very Low) that downstream agents reference. Save the
  label to `.ga4-cache/<property-id>/quality-confidence.json` so later runs
  can read it without re-running the quality audit.
- **conversions**: spawn the `ga4-conversions` agent. After analysis, if at
  least one key event is configured, offer: "Want to see attribution at each
  funnel step? Use `/ga4 attribution <property-id>`".
- **attribution**: first check at least one key event is configured
  (`python scripts/ga4_admin.py --property <id> --key-events --json`); if none,
  return "no key events configured, configure at least `purchase` as a key
  event first". Otherwise spawn the `ga4-attribution` agent. Default window 28
  days; for conversion-lag analysis the agent may extend to 90 days internally.
- **property**: spawn the `ga4-property` agent.

## Authentication

Before any analysis command, verify auth:
```bash
python scripts/ga4_auth.py --check
```

If auth fails, prefer Google's own ADC path - install gcloud and run:

```bash
python scripts/ga4_auth.py --adc          # prints the gcloud command
python scripts/ga4_auth.py --adc --write  # same, but include analytics.edit
```

Run the printed command, then `--check` again. For write features
(`events-edit`, `audiences`, `custom-defs`, `key-events`) the scope must
include `analytics.edit`.

Fallback (no gcloud available, e.g. CI):

```bash
python scripts/ga4_auth.py --oauth --client-secret-file <path>
```

Credentials sources, tried in order:
1. `GOOGLE_APPLICATION_CREDENTIALS` env var (service account / external account)
2. gcloud user ADC at `~/.config/gcloud/application_default_credentials.json`
3. Legacy OAuth at `~/.claude/ga4-credentials.json`

## Multi-Property

GA4 user credentials can access multiple properties. List them with:
```bash
python scripts/ga4_auth.py --properties
```

If the user has multiple properties configured, prompt which property to analyze.

## Reference Files

Load on-demand as needed (do NOT load all at startup):
- `references/recommended-events.md`: GA4 e-commerce event spec and required parameters (preset)
- `references/quotas.md`: Data API and Admin API quota tiers and backoff strategy
- `references/sampling-thresholds.md`: When GA4 samples, how to detect, mitigation

## Date Ranges

Default date ranges per analysis type:
- Funnel, segments, conversions, attribution, property: **28 days** (4 full weeks, controls weekday seasonality)
- Events (data quality sampling): **7 days**
- Override with `--days N` on date-window commands; configuration reads have no date window.

## Funnel Definition

`/ga4 funnel` accepts arbitrary `--steps event1,event2,...`. A
convenience preset for the e-commerce purchase funnel is available:

```
view_item -> add_to_cart -> begin_checkout -> add_payment_info -> purchase
```

The `ga4-events` agent validates that each step in any chosen funnel exists
and fires correctly. For e-commerce flows, an opt-in `--check-postpayment`
flag compares aggregate event counts. Treat its result as a hypothesis;
counts do not establish event order. Review omitted steps explicitly.

## Currency

Reports use the property's configured currency. There is no `--base-currency`
CLI flag. `ga4_utils.normalize_currency` is a Python helper with a static
mid-2025 fallback table; it is not an automatic reporting conversion or a
current exchange-rate source.

## Benchmarks

Findings that include a `metric` / `metric_value` pair are auto-enriched
with unverified heuristic comparisons by `scripts/ga4_benchmarks.py`. The
benchmark vertical is read from the property context (`ga4-context`),
overridable via `--vertical`. Available verticals: ecommerce, saas,
media, lead_gen, finance, travel, education, nonprofit, other.

## Markdown output

The audit CLI defaults to markdown. Saved custom reports default to JSON;
request `--format md` explicitly. The standalone report renderer defaults
to HTML. The
report includes a Property Context section (from `ga4-context`), the
data-confidence label, benchmark verdicts inline with findings, and a
collapsed raw-JSON appendix per agent. Pass `--format html` or
`--format pdf` for the other renderings.

## After Analysis

After any analysis command, offer:
- "Generate a custom report? Use `/ga4 report run <name>`"
- "Run a full audit? Use `/ga4 audit <property-id>`"

## Before interpreting results

Read the matching section of [docs/BEHAVIOR.md](../../docs/BEHAVIOR.md): cache and PII rules, report
limits, reporting identity, consent diagnostics, realtime and comparison reports, advertising
conversions, change history, BigQuery evidence. Benchmarks are unverified heuristics, partial results
are not totals, and `ga4_bigquery.py --execute` can cost money and needs explicit authorization.
