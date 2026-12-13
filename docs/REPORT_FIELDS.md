# Discover report fields

Use the Data API schema before choosing property-specific fields. These are
explicit read operations; running a report does not run either check first.
They use the usual read credentials and scrub all returned strings.

## Metadata

```bash
python scripts/ga4_data.py --property 123 --metadata --json
python scripts/ga4_data.py --property 123 --metadata --no-cache --json
```

MCP: `report_metadata(property_id, use_cache=True)`.

The output contains `dimensions` and `metrics` lists, with the API's available
names, descriptions, types and custom-definition markers in snake_case.
An empty list is returned when the API supplies none. Property `0` requests
standard fields only; a real property ID includes its custom fields.
See [getMetadata](https://developers.google.com/analytics/devguides/reporting/data/v1/rest/v1beta/properties/getMetadata).

Metadata uses the 15-minute query cache. `--no-cache` (or `use_cache=False`)
bypasses both cache reads and writes. Successful custom-dimension,
custom-metric and key-event creates/archives/deletes invalidate that
property's metadata cache. Key events affect their event-specific rate
metrics as described in the [schema](https://developers.google.com/analytics/devguides/reporting/data/v1/api-schema#key_event_rate_metrics_for_each_key_event).
External edits can remain cached until expiry; local invalidation does not
guarantee immediate API propagation. Locked generations prevent local
in-flight reads from refilling invalidated entries; disk failures and live
role changes remain limitations described below.

## Compatibility

```bash
python scripts/ga4_data.py --property 123 --check-compatibility --metrics sessions --dimensions date --filter "eventName = purchase" --json
```

MCP: `check_compatibility(property_id, metrics, dimensions,
filter_expr=None, filter_dict=None)`.

This returns `dimension_compatibilities` and `metric_compatibilities` with
the API's candidate fields and compatibility statuses. Incompatible selected
fields can produce an API error. It checks Core reports only; it cannot
validate funnels or realtime reports. See
[checkCompatibility](https://developers.google.com/analytics/devguides/reporting/data/v1/rest/v1beta/properties/checkCompatibility).

Calls are uncached and do not run a report. Pass the same dimensions, metrics
and dimension filter as the intended report. CLI `--metrics` belongs to this
action; reports still use `--report METRICS`. Omit metrics or dimensions to
leave that selection empty. Add `date` explicitly when checking a daily
report. Dates, quota availability, data presence and permissions at a later
report request are not established by a successful compatibility response.

The MCP/Python `filter_dict` accepts the same shorthand or raw dimension
FilterExpression as `run_report` and takes precedence over `filter_expr`.
Compatibility does not expose metric filters; reports accept `--metric-filter`.
Use the existing report
path after inspecting the result; no field is automatically removed or replaced.

Parameter aggregate metrics return `coverage_pct: null` with `status: not_measurable`; positive revenue is not proof of complete tagging. Segment audits use the API `sessionKeyEventRate` and label findings `session_key_event_rate`.

Reports accept --limit (default 10000, maximum 250000), --page-size and --max-pages (default 10, maximum 100), --start-date/--end-date, --metric-filter JSON and --order-bys JSON. Responses expose complete, pages_fetched and incomplete_reason; do not treat partial results as totals. Partial results are not cached. Saved reports validate their schema, apply these options plus dimension_filter, and honor default_format unless --format overrides it. A saved segment is ANDed with the report filter. See docs/REPORT_FIELDS.md.

Pagination orders dimensions to stabilize offsets; it cannot guarantee a snapshot while source data changes. Every page retains its sampling and quota metadata under metadata.pages. Counts and rates are never summed across pages. Saved reports allow name, description, metrics, dimensions, default_days, default_format, dimension_filter, metric_filter, order_bys, limit, page_size, max_pages, start_date and end_date. Dates are ISO calendar dates and must be provided together. --days on a saved report overrides stored dates. Unknown definition/filter fields fail locally.

Funnel reports accept 2-10 unique steps and retain missing steps by default. --drop-missing explicitly changes the requested funnel. --check-postpayment is advisory and never removes steps. Validation uses the complete requested date window. Numbered API step names are normalized; breakdown rates use the named dimension and RESERVED_TOTAL rows, never summed segment populations. Missing totals or malformed rows produce an error instead of fabricated rates.

Read operations share a 100-request budget, including retries and Admin pages; a full audit shares it across workers. Python callers can use ga4_transport.read_budget(max_requests=N), with N from 1 to 1000. Transient reads have at most three attempts with a 30-second RPC timeout and GAPIC retries disabled. Auth, permission and quota failures are not retried. CLI/MCP and partial Admin errors expose stable categories; partial failures are not successful checks or cached results. Admin writes do not use this retry helper.

API cache entries expire after 15 minutes and are isolated by resolved account/token identity, granted or declared scopes, and quota project. Only hashes are stored; credential files are never opened by the cache. Unidentified clients use a process-local random namespace. Every successful Admin write invalidates all API queries for that property across namespaces. Locked generation checks prevent older in-flight reads from refilling invalidated entries. Cache I/O failure disables reuse in the current process; other processes can remain stale until expiry if the shared disk cannot be updated. Role revocations cannot be verified offline. Context uses a separate 24-hour expiry and the same identity isolation; --refresh still forces refresh. Run python scripts/ga4_utils.py --cleanup-cache to remove only expired toolkit cache JSON files, including legacy entries; unrelated files and generation markers are retained.

Use ga4_admin.py --property ID --user-provided-data to read alpha UPD settings, or --consent-diagnostics for UPD and reporting identity plus the remaining manual evidence. MCP exposes user_provided_data_settings and consent_diagnostics. Older clients return unsupported for missing methods. Disabled boolean values are preserved. These reads do not establish per-event consent, consent-mode correctness, modeled-data completeness or legal compliance; inspect tag/CMP configuration and aggregate export privacy_info separately. No consent setting is changed.

Key-event capacity uses the API custom flag: default key events do not consume the custom limit. At the Standard boundary, creation reads the current property service level: Standard permits 30 custom key events and Analytics 360 permits 50. Unknown service levels defer enforcement to the API. Auth --check --write reports edit-scope evidence and rejects missing or unknown edit scopes; declared scopes are distinguished from granted scopes and do not establish a property role. Legacy OAuth never adds unconsented scopes to stored credentials. Each write still requires its own y/N approval.

Saved CSV report files preserve their rendered line endings on Windows, including quoted multiline fields, without introducing blank rows.

### Generic MCP `report`

The default limit is 200 rows. With a calendar dimension such as `date`, `yearMonth`,
or `isoYearIsoWeek`, the tool sorts calendar dimensions first. An incomplete result
is an earliest prefix. Later buckets can be absent and the final returned bucket can
contain only some breakdown rows. Start with `dimensions=["date"]` for the trend,
then request detail for the period of interest. For a period total request the metric
without breakdown dimensions. Summing ranked slices can miss omitted rows or double
count users. Recurring dimensions such as `dayOfWeek` alone use first-metric ranking.

`row_scope.order` identifies chronological or descending first-metric order. For
readable chronological values the scope reports the first, last and number of distinct
observed buckets of its leading dimension. These describe returned rows only.
`complete` describes pagination. GA4 sampling, thresholding and other reporting
limitations can still affect a fully paginated result.
