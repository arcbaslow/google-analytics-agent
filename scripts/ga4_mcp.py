"""GA4 MCP server. Exposes the ga4_* CLI surface as MCP tools over stdio.

Reads/analysis return structured JSON unchanged from the underlying modules
(PII scrubbing and caching are inherited). Admin writes use a dry-run-first
confirmation contract: confirm=false (default) returns the resolved change
and makes no API call. Writes also require the owner's approval in a
terminal or on the host's approvals page; confirm=true cannot approve a write.
"""

from __future__ import annotations

import functools
from typing import Any, Callable, TypeVar, cast

import ga4_admin
import ga4_advertising
import ga4_approval
import ga4_audience_templates
import ga4_audit
import ga4_auth
import ga4_benchmarks
import ga4_bigquery
import ga4_context
import ga4_data
import ga4_definitions
import ga4_events
import ga4_explore
import ga4_funnel
from ga4_transport import error_result, read_budget
from ga4_utils import scrub_pii
from mcp.types import ToolAnnotations


def _resolve_version() -> str:
    """Resolve the installed package version for the server handshake. Falls back
    to a source marker when the package isn't installed (e.g. running from a raw
    checkout without `pip install`)."""
    try:
        from importlib.metadata import PackageNotFoundError, version

        try:
            return version("google-analytics-agent")
        except PackageNotFoundError:
            return "0.0.0+source"
    except Exception:
        return "0.0.0+source"


mcp: Any
try:
    from mcp.server import MCPServer  # type: ignore[attr-defined, unused-ignore]
except ImportError:  # mcp 1.x
    from mcp.server.fastmcp import FastMCP  # type: ignore[attr-defined, unused-ignore]

    mcp = FastMCP("google-analytics-agent")
    # FastMCP has no `version` constructor argument; the underlying low-level server
    # otherwise reports the `mcp` library's own version on initialize.
    mcp._mcp_server.version = _resolve_version()
else:
    mcp = MCPServer("google-analytics-agent", version=_resolve_version())

F = TypeVar("F", bound=Callable[..., Any])

# mcp 2.x renames the field and keeps readOnlyHint as its alias.
READ = ToolAnnotations.model_validate({"readOnlyHint": True})

# The CLI keeps 10000; an MCP result lands in the model's context.
DEFAULT_ROW_LIMIT = 200


def _is_reauth_error(exc: BaseException) -> bool:
    """True for credential errors that a client fixes by re-authenticating:
    google-auth refresh failures (expired/revoked ADC) and API call errors that
    are 401s or carry a 'Reauthentication is needed' message."""
    try:
        from google.auth.exceptions import RefreshError

        if isinstance(exc, RefreshError):
            return True
    except ImportError:
        pass
    try:
        from google.api_core.exceptions import Unauthenticated

        if isinstance(exc, Unauthenticated):
            return True
    except ImportError:
        pass
    return "reauthentication is needed" in str(exc).lower()


def _auth_guarded(fn: F) -> F:
    """Wrap a tool so a credentials problem becomes a structured result instead of
    a stack trace over the wire. Covers both unresolved credentials
    (AuthRequiredError) and expired/revoked credentials surfaced at call time."""

    @functools.wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        try:
            with read_budget():
                return scrub_pii(fn(*args, **kwargs))
        except ga4_admin.ConfirmationRequiredError as e:
            return {"error": "confirmation_required", "applied": False, "hint": scrub_pii(str(e))}
        except ga4_auth.AuthRequiredError as e:
            return {"error": "auth_required", "hint": scrub_pii(e.hint)}
        except Exception as e:
            if _is_reauth_error(e):
                return {
                    "error": "auth_required",
                    "hint": "Credentials are expired or require reauthentication. Run:\n  "
                    + ga4_auth.adc_command(write=False),
                }
            result = error_result(e)
            if result["error"] != "unexpected_error":
                return result
            raise RuntimeError(f"{type(e).__name__}: {scrub_pii(str(e))}") from None

    return cast(F, wrapper)


@mcp.tool(annotations=READ)
@_auth_guarded
def bigquery_dry_run(
    billing_project: str,
    source_project: str,
    dataset: str,
    location: str,
    start_date: str,
    end_date: str,
    template: str,
    event_name: str | None = None,
    parameters: list[str] | None = None,
    steps: list[str] | None = None,
    window_seconds: int = 3600,
    max_bytes: int = 1073741824,
) -> dict[str, Any]:
    """Estimate a fixed GA4 export aggregate query. Execution is CLI-only and may incur costs."""
    return ga4_bigquery.aggregate_evidence(
        billing_project,
        source_project,
        dataset,
        location,
        start_date,
        end_date,
        template,
        event_name,
        parameters,
        steps,
        window_seconds,
        max_bytes,
        execute=False,
    )


@mcp.tool(annotations=READ)
@_auth_guarded
def realtime_report(
    property_id: str,
    metrics: list[str],
    dimensions: list[str],
    start_minutes_ago: int = 29,
    end_minutes_ago: int = 0,
    filter_dict: dict[str, Any] | None = None,
    limit: int = DEFAULT_ROW_LIMIT,
) -> dict[str, Any]:
    """Read uncached realtime rows. complete=false means the rows are cut, not totals or a
    top-N: raise limit. Minute 30–59 needs GA360."""
    return ga4_explore.realtime_report(
        property_id, metrics, dimensions, start_minutes_ago, end_minutes_ago, filter_dict, limit
    )


@mcp.tool(annotations=READ)
@_auth_guarded
def comparison_report(
    property_id: str,
    metrics: list[str],
    dimensions: list[str],
    comparisons: list[dict[str, Any]],
    date_ranges: list[dict[str, str]],
    limit: int = DEFAULT_ROW_LIMIT,
    page_size: int = 10000,
    max_pages: int = 10,
) -> dict[str, Any]:
    """Compare named groups and dates within one property, preserving API rows and metadata.
    Rows are sorted by dimension: complete=false means a cut, not totals or a top-N; raise limit."""
    return ga4_explore.comparison_report(
        property_id, metrics, dimensions, comparisons, date_ranges, limit, page_size, max_pages
    )


@mcp.tool(annotations=READ)
@_auth_guarded
def reporting_annotations(property_id: str, start_date: str, end_date: str) -> dict[str, Any]:
    """Read annotations in an explicit date range; annotations do not prove causation."""
    return ga4_admin.list_annotations(property_id, start_date, end_date)


@mcp.tool(annotations=READ)
@_auth_guarded
def change_history(
    account_id: str, property_id: str, start_date: str, end_date: str
) -> dict[str, Any]:
    """Read API-supported changes in UTC dates. Requires edit scope but performs no write."""
    return ga4_admin.search_change_history(account_id, property_id, start_date, end_date)


@mcp.tool(annotations=READ)
@_auth_guarded
def audience_template(
    template: str,
    display_name: str,
    events: list[str],
    membership_days: int = 30,
    parameter: str | None = None,
    threshold: float | None = None,
    window_seconds: int | None = None,
) -> dict[str, Any]:
    """Build an offline audience definition. Creating it separately still requires terminal y/N."""
    return ga4_audience_templates.audience_template(
        template, display_name, events, membership_days, parameter, threshold, window_seconds
    )


@mcp.tool(annotations=READ)
def benchmarks(vertical: str = "other") -> dict[str, Any]:
    """Return unverified heuristic bands for a vertical, with provenance labels."""
    v = ga4_benchmarks.normalize_vertical(vertical)
    return {"vertical": v, "bands": ga4_benchmarks.benchmarks_for(v)}


@mcp.tool(annotations=READ)
@_auth_guarded
def audit(property_id: str, days: int = 28, vertical: str | None = None) -> dict[str, Any]:
    """Run the full GA4 audit. Returns agent outputs, context, vertical, confidence."""
    agents, ctx, resolved_vertical, confidence = ga4_audit.orchestrate(
        property_id, days=days, vertical_override=vertical
    )
    return {
        "agents": agents,
        "context": ctx,
        "vertical": resolved_vertical,
        "confidence": confidence,
    }


@mcp.tool(annotations=READ)
@_auth_guarded
def context(property_id: str, refresh: bool = False) -> dict[str, Any]:
    """Profile the property's live site: vertical, platform, framework, sitemap."""
    return ga4_context.build_property_context(property_id, force=refresh)


@mcp.tool(annotations=READ)
@_auth_guarded
def funnel(
    property_id: str,
    steps: list[str],
    days: int = 28,
    check_postpayment: bool = False,
) -> dict[str, Any]:
    """Build a funnel from an ordered list of event names."""
    return ga4_funnel.build_funnel(
        property_id, steps=steps, days=days, check_postpayment=check_postpayment
    )


@mcp.tool(annotations=READ)
@_auth_guarded
def events(property_id: str, days: int = 7) -> dict[str, Any]:
    """List distinct events seen on the property."""
    return ga4_events.list_events(property_id, days=days)


@mcp.tool(annotations=READ)
@_auth_guarded
def check_events(property_id: str, event_names: list[str], days: int = 7) -> dict[str, Any]:
    """Check presence of specific events."""
    return ga4_events.check_events(property_id, event_names, days=days)


@mcp.tool(annotations=READ)
@_auth_guarded
def quality(property_id: str, days: int = 28) -> dict[str, Any]:
    """Run the data-quality audit (sampling, direct share, not-set share)."""
    return ga4_audit.run_quality(property_id, days=days)


@mcp.tool(annotations=READ)
@_auth_guarded
def conversions(property_id: str) -> dict[str, Any]:
    """Audit key-events (conversions) configuration."""
    return ga4_audit.run_conversions(property_id)


@mcp.tool(annotations=READ)
@_auth_guarded
def attribution(
    property_id: str, days: int = 28, primary_event: str = "purchase"
) -> dict[str, Any]:
    """Channel attribution analysis."""
    return ga4_audit.run_attribution(property_id, days=days, primary_event=primary_event)


@mcp.tool(annotations=READ)
@_auth_guarded
def property_config(property_id: str) -> dict[str, Any]:
    """Property configuration audit."""
    return ga4_audit.run_property(property_id)


@mcp.tool(annotations=READ)
@_auth_guarded
def user_provided_data_settings(property_id: str) -> dict[str, Any]:
    """Read property UPD configuration; does not establish event consent."""
    return ga4_admin.get_user_provided_data_settings(property_id)


@mcp.tool(annotations=READ)
@_auth_guarded
def consent_diagnostics(property_id: str) -> dict[str, Any]:
    """Read UPD/identity settings and list the tag/export evidence still needed."""
    return ga4_admin.get_consent_diagnostics(property_id)


@mcp.tool(annotations=READ)
@_auth_guarded
def report(
    property_id: str,
    metrics: list[str],
    dimensions: list[str],
    days: int = 28,
    limit: int = DEFAULT_ROW_LIMIT,
) -> dict[str, Any]:
    """Return chronological rows when a calendar dimension is present, otherwise rank by
    the first metric. An incomplete chronological prefix can omit later buckets or cut
    the last breakdown bucket. Run a date-only rollup first, then break down the dates
    of interest. Never sum ranked slices for period totals. Complete describes pagination.
    """
    calendar_dimensions = {
        "date",
        "dateHour",
        "dateHourMinute",
        "year",
        "isoYear",
        "yearMonth",
        "yearWeek",
        "isoYearIsoWeek",
    }
    dates = [d for d in dimensions if d in calendar_dimensions]
    if dates:
        dimensions = dates + [d for d in dimensions if d not in dates]
    order_bys = (
        [{"metric": {"metric_name": metrics[0]}, "desc": True}] if metrics and not dates else None
    )
    result = ga4_data.run_report(
        property_id,
        metrics=metrics,
        dimensions=dimensions,
        days=days,
        limit=limit,
        order_bys=order_bys,
    )

    if dates:
        bucket = dates[0]
        scope: dict[str, Any] = {"order": "chronological", "dimension": bucket}
        values = [row.get(bucket) for row in result["rows"]]
        if values and all(isinstance(v, str) and v.isascii() and v.isdigit() for v in values):
            scope.update(
                first_observed=values[0],
                last_observed=values[-1],
                observed_buckets=len(set(values)),
            )
            if result.get("complete") is False and len(dimensions) > 1:
                scope["last_bucket_may_be_partial"] = True
    elif metrics:
        scope = {"order": "metric_desc", "metric": metrics[0]}
    else:
        return result
    return {**result, "row_scope": scope}


@mcp.tool(annotations=READ)
@_auth_guarded
def report_metadata(property_id: str, use_cache: bool = True) -> dict[str, Any]:
    """Discover standard/custom report fields; property 0 returns standard fields only."""
    return ga4_data.get_metadata(property_id, use_cache=use_cache)


@mcp.tool(annotations=READ)
@_auth_guarded
def conversion_metadata(property_id: str) -> dict[str, Any]:
    """Discover alpha conversion action identifiers and advertising report fields."""
    return ga4_advertising.conversion_metadata(property_id)


@mcp.tool(annotations=READ)
@_auth_guarded
def advertising_report(
    property_id: str,
    metrics: list[str],
    dimensions: list[str],
    start_date: str,
    end_date: str,
    conversion_actions: list[str] | None = None,
    attribution_model: str = "DATA_DRIVEN",
    limit: int = DEFAULT_ROW_LIMIT,
) -> dict[str, Any]:
    """Explicit alpha advertising conversion report, separate from key-event reports.
    Rows are sorted by dimension: complete=false means a cut, not totals or a top-N; raise limit."""
    return ga4_advertising.run_conversion_report(
        property_id,
        metrics,
        dimensions,
        start_date,
        end_date,
        conversion_actions,
        attribution_model,
        limit,
    )


@mcp.tool(annotations=READ)
@_auth_guarded
def check_compatibility(
    property_id: str,
    metrics: list[str],
    dimensions: list[str],
    filter_expr: str | None = None,
    filter_dict: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Explicit uncached Core report compatibility read, not a funnel/realtime check.

    Uses report dimension-filter semantics; filter_dict takes precedence.
    Incompatible selected fields may return an API error.
    """
    return ga4_data.check_compatibility(
        property_id, metrics, dimensions, filter_expr=filter_expr, filter_dict=filter_dict
    )


def _preview(would_apply: Any) -> dict[str, Any]:
    return {
        "preview": True,
        "applied": False,
        "would_apply": would_apply,
        "note": "Dry run. No API call made. Apply in an interactive CLI terminal after reviewing its y/N prompt; confirm=true is not terminal approval.",
    }


# A host serving an approvals page sets this to "<issuer>/approvals" when it registers the tools.
APPROVAL_URL: str | None = None


@mcp.tool()
@_auth_guarded
def propose_admin_write(
    operation: str | None = None,
    arguments: dict[str, Any] | None = None,
    expires_seconds: int = 300,
    operations: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Save one write (operation, arguments) or 1-10 writes (operations=[{"operation", "arguments"}]) for the owner's approval; never execute them."""
    result = ga4_approval.propose(operation, arguments, expires_seconds, operations=operations)
    if APPROVAL_URL:
        del result["approval_command"]
        result["approval_url"] = APPROVAL_URL
        result["instruction"] = (
            "The owner reviews and approves this proposal on the approvals page after signing in."
            " Do not approve it or act on the page for them."
        )
    return result


@mcp.tool(annotations=READ)
@_auth_guarded
def admin_proposal_status(proposal_id: str, digest: str) -> dict[str, Any]:
    """Inspect a proposal's outcome. This tool cannot approve or execute a write."""
    return ga4_approval.proposal_status(proposal_id, digest)


def _applied(result: Any) -> dict[str, Any]:
    return {"preview": False, "applied": True, "result": result}


@mcp.tool()
@_auth_guarded
def add_key_event(
    property_id: str,
    event_name: str,
    counting_method: str = "ONCE_PER_EVENT",
    confirm: bool = False,
) -> dict[str, Any]:
    """Create a key event (conversion). Preview by default; execution also requires interactive y/N approval."""
    if not confirm:
        return _preview({"event_name": event_name, "counting_method": counting_method})
    return _applied(
        ga4_admin.create_key_event(property_id, event_name, counting_method=counting_method)
    )


@mcp.tool()
@_auth_guarded
def delete_key_event(name: str, confirm: bool = False) -> dict[str, Any]:
    """Delete a key event by full resource name. Preview by default; execution also requires interactive y/N approval."""
    if not confirm:
        return _preview({"name": name})
    return _applied(ga4_admin.delete_key_event(name))


@mcp.tool()
@_auth_guarded
def create_audience(
    property_id: str, definition: dict[str, Any], confirm: bool = False
) -> dict[str, Any]:
    """Create an audience from a definition dict. Preview by default; execution also requires interactive y/N approval."""
    if not confirm:
        return _preview(definition)
    return _applied(ga4_admin.create_audience(property_id, definition))


@mcp.tool()
@_auth_guarded
def archive_audience(audience_name: str, confirm: bool = False) -> dict[str, Any]:
    """Archive an audience by full resource name. Preview by default; execution also requires interactive y/N approval."""
    if not confirm:
        return _preview({"audience_name": audience_name})
    return _applied(ga4_admin.archive_audience(audience_name))


@mcp.tool()
@_auth_guarded
def add_custom_dimension(
    property_id: str,
    parameter_name: str,
    display_name: str,
    scope: str = "EVENT",
    description: str = "",
    confirm: bool = False,
) -> dict[str, Any]:
    """Create a custom dimension. Preview by default; execution also requires interactive y/N approval."""
    if not confirm:
        return _preview(
            {
                "parameter_name": parameter_name,
                "display_name": display_name,
                "scope": scope,
                "description": description,
            }
        )
    return _applied(
        ga4_admin.create_custom_dimension(
            property_id, parameter_name, display_name, scope, description
        )
    )


@mcp.tool()
@_auth_guarded
def add_custom_metric(
    property_id: str,
    parameter_name: str,
    display_name: str,
    measurement_unit: str,
    scope: str = "EVENT",
    description: str = "",
    confirm: bool = False,
) -> dict[str, Any]:
    """Create a custom metric. Preview by default; execution also requires interactive y/N approval."""
    if not confirm:
        return _preview(
            {
                "parameter_name": parameter_name,
                "display_name": display_name,
                "measurement_unit": measurement_unit,
                "scope": scope,
                "description": description,
            }
        )
    return _applied(
        ga4_admin.create_custom_metric(
            property_id, parameter_name, display_name, measurement_unit, scope, description
        )
    )


@mcp.tool()
@_auth_guarded
def archive_custom_dimension(name: str, confirm: bool = False) -> dict[str, Any]:
    """Archive a custom dimension by full resource name. Preview by default; execution also requires interactive y/N approval."""
    if not confirm:
        return _preview({"name": name})
    return _applied(ga4_admin.archive_custom_dimension(name))


@mcp.tool()
@_auth_guarded
def archive_custom_metric(name: str, confirm: bool = False) -> dict[str, Any]:
    """Archive a custom metric by full resource name. Preview by default; execution also requires interactive y/N approval."""
    if not confirm:
        return _preview({"name": name})
    return _applied(ga4_admin.archive_custom_metric(name))


@mcp.tool()
@_auth_guarded
def add_event_edit_rule(
    property_id: str, stream_id: str, definition: dict[str, Any], confirm: bool = False
) -> dict[str, Any]:
    """Create an event edit rule on a data stream. Preview by default; execution also requires interactive y/N approval."""
    if not confirm:
        return _preview({"stream_id": stream_id, "definition": definition})
    return _applied(ga4_admin.create_event_edit_rule(property_id, stream_id, definition))


@mcp.tool()
@_auth_guarded
def add_event_create_rule(
    property_id: str, stream_id: str, definition: dict[str, Any], confirm: bool = False
) -> dict[str, Any]:
    """Create an event create rule on a data stream. Preview by default; execution also requires interactive y/N approval."""
    if not confirm:
        return _preview({"stream_id": stream_id, "definition": definition})
    return _applied(ga4_admin.create_event_create_rule(property_id, stream_id, definition))


@mcp.tool()
@_auth_guarded
def delete_event_edit_rule(rule_name: str, confirm: bool = False) -> dict[str, Any]:
    """Delete an event edit rule by full resource name. Preview by default; execution also requires interactive y/N approval."""
    if not confirm:
        return _preview({"rule_name": rule_name})
    return _applied(ga4_admin.delete_event_edit_rule(rule_name))


@mcp.tool(annotations=READ)
@_auth_guarded
def property_details(property_id: str) -> dict[str, Any]:
    """Fetch the property summary from the Admin API."""
    return ga4_admin.get_property_details(property_id)


@mcp.tool(annotations=READ)
@_auth_guarded
def data_streams(property_id: str) -> list[dict[str, Any]]:
    """List the data streams configured on the property."""
    return ga4_admin.list_data_streams(property_id)


@mcp.tool(annotations=READ)
@_auth_guarded
def custom_defs(property_id: str) -> dict[str, Any]:
    """List custom dimensions and metrics on the property."""
    return ga4_admin.list_custom_defs(property_id)


@mcp.tool(annotations=READ)
@_auth_guarded
def key_events(property_id: str) -> list[dict[str, Any]]:
    """List the key events (conversions) on the property."""
    return ga4_admin.list_key_events(property_id)


@mcp.tool(annotations=READ)
@_auth_guarded
def attribution_settings(property_id: str) -> dict[str, Any]:
    """Read the property's attribution settings."""
    return ga4_admin.get_attribution_settings(property_id)


@mcp.tool(annotations=READ)
@_auth_guarded
def reporting_identity(property_id: str) -> dict[str, Any]:
    """Read the selected reporting identity; does not change the property."""
    return ga4_admin.get_reporting_identity_settings(property_id)


@mcp.tool(annotations=READ)
@_auth_guarded
def list_audiences(property_id: str) -> list[dict[str, Any]]:
    """List the audiences on the property."""
    return ga4_admin.list_audiences(property_id)


@mcp.tool(annotations=READ)
@_auth_guarded
def list_event_rules(property_id: str, stream_id: str) -> dict[str, Any]:
    """List event edit and create rules for a data stream."""
    return ga4_admin.list_event_rules(property_id, stream_id)


@mcp.tool(annotations=READ)
def list_segments() -> list[dict[str, Any]]:
    """List locally stored segment definitions."""
    return ga4_definitions.list_segments()


@mcp.tool(annotations=READ)
def list_saved_reports() -> list[dict[str, Any]]:
    """List locally stored custom report definitions."""
    return ga4_definitions.list_report_defs()


@mcp.tool(annotations=READ)
@_auth_guarded
def run_saved_report(name: str, property_id: str, days: int | None = None) -> Any:
    """Run a saved custom report definition against a property."""
    return ga4_definitions.run_report_def(name, property_id, days_override=days)


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
