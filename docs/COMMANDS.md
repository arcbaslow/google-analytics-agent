# Command reference

Every feature is a Python CLI. Same flags across runtimes.

## Context

| Command | Purpose |
|---------|---------|
| `python scripts/ga4_context.py --property X --analyze --json` | Extract web-stream URL, fetch homepage/robots/sitemap, infer vertical/platform/framework, cache result |
| `python scripts/ga4_context.py --property X --refresh --json` | Force re-analysis |
| `python scripts/ga4_context.py --property X --show --json` | Print cached context |
| `python scripts/ga4_context.py --url https://example.com --analyze --json` | One-off URL analysis |

## Benchmarks

| Command | Purpose |
|---------|---------|
| `python scripts/ga4_benchmarks.py --list-verticals` | List shipped verticals |
| `python scripts/ga4_benchmarks.py --vertical ecommerce --all-metrics` | Print every metric's band for a vertical |
| `python scripts/ga4_benchmarks.py --compare bounce_rate 0.72 --vertical ecommerce` | Single-value comparison |

## Reports

| Command | Purpose |
|---------|---------|
| `python scripts/ga4_report.py --property X --inputs a.json,b.json --format md --output audit.md` | Render markdown audit (no emoji) with context + benchmarks |
| `python scripts/ga4_report.py --property X --inputs ... --format html --output audit.html` | HTML version |
| `python scripts/ga4_report.py --property X --inputs ... --format pdf --output audit.pdf` | PDF via WeasyPrint |
| `python scripts/ga4_definitions.py --run-report NAME --property X --format md --output report.md` | Markdown for a saved custom report |

## Read

| Command | Purpose |
|---------|---------|
| `python scripts/ga4_data.py --property X --report eventCount --dimensions eventName --days 28 --json` | Generic runReport |
| `python scripts/ga4_data.py --property X --funnel-report --steps event1,event2,event3 --days 28 --json` | Funnel report |
| `python scripts/ga4_events.py --property X --list-events --days 7 --json` | Distinct events |
| `python scripts/ga4_events.py --property X --check-events e1,e2 --days 7 --json` | Presence check |
| `python scripts/ga4_events.py --property X --event-params purchase --days 7 --json` | Parameter proxies and unmeasurable coverage for one event |
| `python scripts/ga4_funnel.py --property X --steps e1,e2,e3 --days 28 --json` | Funnel with rates and leakiest-step |
| `python scripts/ga4_admin.py --property X --details --json` | Property summary |
| `python scripts/ga4_admin.py --property X --streams --json` | Data streams |
| `python scripts/ga4_admin.py --property X --custom-defs --json` | Custom dimensions and metrics |
| `python scripts/ga4_admin.py --property X --key-events --json` | Key events |
| `python scripts/ga4_admin.py --property X --attribution-settings --json` | Attribution model |
| `python scripts/ga4_admin.py --property X --list-audiences --json` | Audiences |
| `python scripts/ga4_admin.py --property X --stream Y --list-event-rules --json` | EventEditRule / EventCreateRule |

## Write (need `analytics.edit` scope)

| Command | Purpose |
|---------|---------|
| `python scripts/ga4_admin.py --property X --stream Y --add-edit-rule path.json --json` | Create an EventEditRule from a JSON definition |
| `python scripts/ga4_admin.py --property X --stream Y --add-create-rule path.json --json` | Create an EventCreateRule |
| `python scripts/ga4_admin.py --rule-name <full> --delete-edit-rule --json` | Delete an EventEditRule |
| `python scripts/ga4_admin.py --property X --create-audience path.json --json` | Create an audience |
| `python scripts/ga4_admin.py --audience-name <full> --archive-audience --json` | Archive an audience |
| `python scripts/ga4_admin.py --property X --add-custom-dim --parameter-name P --display-name D --scope EVENT --json` | Create a custom dimension |
| `python scripts/ga4_admin.py --property X --add-custom-metric --parameter-name P --display-name D --measurement-unit STANDARD --json` | Create a custom metric |
| `python scripts/ga4_admin.py --archive-custom-dim <full> --json` | Archive a custom dimension |
| `python scripts/ga4_admin.py --property X --add-key-event purchase --json` | Mark an event as a key event |
| `python scripts/ga4_admin.py --delete-key-event <full> --json` | Unmark a key event |

## Local definitions (no API write)

| Command | Purpose |
|---------|---------|
| `python scripts/ga4_definitions.py --save-segment "name" --field F --op OP --value V` | Save a reusable filter expression |
| `python scripts/ga4_definitions.py --save-segment-json "name" path.json` | Save a raw FilterExpression |
| `python scripts/ga4_definitions.py --list-segments` | List stored segments |
| `python scripts/ga4_definitions.py --save-report name path.json` | Save a custom report definition |
| `python scripts/ga4_definitions.py --list-reports` | List stored reports |
| `python scripts/ga4_definitions.py --run-report name --property X [--format md\|html\|pdf\|json\|csv] [--segment NAME] [--output path]` | Run a stored report |
