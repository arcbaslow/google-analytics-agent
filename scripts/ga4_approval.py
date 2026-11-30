"""Persist Admin proposals for an expiring, single-use approval by the owner.

The owner approves in a terminal (y/N per operation) or on the connector's
approvals page through approve_by_host. Neither is an MCP tool. This module
never supplies y to the Admin confirmation gate and never unwraps a writer.
"""

from __future__ import annotations

import argparse
import hashlib
import inspect
import json
import os
import re
import secrets
import sys
import time
from pathlib import Path

import ga4_admin
from ga4_transport import error_result
from ga4_utils import scrub_pii, scrub_response

PROPOSALS_DIR = Path.home() / ".claude" / "ga4-proposals"
OPERATIONS = (
    "create_event_edit_rule",
    "update_event_edit_rule",
    "delete_event_edit_rule",
    "reorder_event_edit_rules",
    "create_event_create_rule",
    "delete_event_create_rule",
    "create_audience",
    "update_audience_metadata",
    "archive_audience",
    "create_custom_dimension",
    "archive_custom_dimension",
    "create_custom_metric",
    "archive_custom_metric",
    "create_key_event",
    "delete_key_event",
)
_ALPHABET = str.maketrans("0123456789abcdef", "abcdefghijklmnop")


def _opaque(value):
    # Alphabetic base16 preserves entropy without looking like a phone number
    # to the mandatory response scrubber. These are opaque identifiers.
    return value.hex().translate(_ALPHABET)


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _digest(payload):
    return _opaque(hashlib.sha256(_canonical(payload).encode()).digest())


def _path(proposal_id, suffix=".json"):
    if not isinstance(proposal_id, str) or not re.fullmatch(r"[a-p]{32}", proposal_id):
        raise ValueError("invalid proposal identifier")
    path = PROPOSALS_DIR / (proposal_id + suffix)
    if path.is_symlink():
        raise ValueError("proposal paths must not be symlinks")
    return path


def _write_new(path, value):
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as file:
        json.dump(value, file, allow_nan=False)


def _bind(index, entry):
    if not isinstance(entry, dict) or set(entry) != {"operation", "arguments"}:
        raise ValueError(f"operations[{index}] needs exactly operation and arguments")
    if entry["operation"] not in OPERATIONS:
        raise ValueError(f"operations[{index}]: unsupported Admin write operation")
    if not isinstance(entry["arguments"], dict):
        raise ValueError(f"operations[{index}]: arguments must be a JSON object")
    try:
        bound = inspect.signature(getattr(ga4_admin, entry["operation"])).bind(**entry["arguments"])
    except TypeError as exc:
        raise ValueError(f"operations[{index}]: {exc}") from None
    bound.apply_defaults()
    return {"operation": entry["operation"], "arguments": bound.arguments}


def _property(entry):
    arguments = entry["arguments"]
    if "property_id" in arguments:
        return str(arguments["property_id"])
    for value in arguments.values():
        match = isinstance(value, str) and ga4_admin._PROPERTY_IN_NAME_RE.match(value)
        if match:
            return match.group(1)
    return None


def _validated(operations):
    """Everything propose() enforces; _load re-applies it to files on disk."""
    if not isinstance(operations, list) or not 1 <= len(operations) <= 10:
        raise ValueError("operations must list 1 to 10 writes")
    proposal = json.loads(
        _canonical({"operations": [_bind(i, entry) for i, entry in enumerate(operations)]})
    )
    if len({_property(entry) for entry in proposal["operations"]}) > 1:
        raise ValueError("one proposal may target only one property")
    if scrub_pii(proposal) != proposal:
        raise ValueError(
            "proposal contains sensitive values; remove them before requesting approval"
        )
    if len(_canonical(proposal).encode()) > 64000:
        raise ValueError("proposal exceeds 64 KB")
    return proposal


@scrub_response
def propose(operation=None, arguments=None, expires_seconds=300, operations=None):
    """Bind defaults without auth or API access; reject hidden sensitive input."""
    if (operation is None) == (operations is None):
        raise ValueError("pass either operation and arguments, or operations")
    if operations is None:
        operations = [{"operation": operation, "arguments": arguments}]
    if type(expires_seconds) is not int or not 30 <= expires_seconds <= 900:
        raise ValueError("expires_seconds must be between 30 and 900")
    proposal = _validated(operations)
    proposal_id = _opaque(secrets.token_bytes(16))
    payload = {"id": proposal_id, "proposal": proposal, "expires_at": time.time() + expires_seconds}
    digest = _digest(payload)
    PROPOSALS_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
    _write_new(_path(proposal_id), payload)
    return {
        "proposal_id": proposal_id,
        "digest": digest,
        "proposal": proposal,
        "expires_at": payload["expires_at"],
        "applied": False,
        "approval_command": f"python scripts/ga4_approval.py --approve {proposal_id} --digest {digest}",
        "instruction": "The owner must run this command in their own terminal, review each operation, and answer y/N. Do not supply the answer for them.",
    }


def _read(proposal_id):
    path = _path(proposal_id)
    stat = path.stat()
    if stat.st_size > 68000:
        raise ValueError("proposal exceeds size limit")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except RecursionError:
        raise ValueError("invalid proposal file") from None
    if not isinstance(payload, dict):
        raise ValueError("invalid proposal file")
    expires_at = payload.get("expires_at")
    # A few seconds of slack: the file is written just after expires_at is computed.
    if type(expires_at) not in (int, float) or expires_at > stat.st_mtime + 905:
        raise ValueError("proposal expiry is invalid or later than 900 seconds")
    return payload, stat.st_mtime


def _load(proposal_id, digest):
    if not isinstance(digest, str) or not re.fullmatch(r"[a-p]{64}", digest):
        raise ValueError("invalid proposal digest")
    payload, _ = _read(proposal_id)
    if payload.get("id") != proposal_id or not secrets.compare_digest(_digest(payload), digest):
        raise ValueError("proposal changed or digest does not match")
    stored = payload.get("proposal")
    # Proposals saved before multi-operation support hold one operation directly.
    operations = stored.get("operations", [stored]) if isinstance(stored, dict) else None
    try:
        proposal = _validated(operations)
    except RecursionError:
        raise ValueError("invalid proposal file") from None
    if stored != proposal and [stored] != proposal["operations"]:
        raise ValueError("proposal file does not match what propose() saves")
    return {**payload, "proposal": proposal}


@scrub_response
def proposal_status(proposal_id, digest):
    payload = _load(proposal_id, digest)
    result = _path(proposal_id, ".result.json")
    if result.exists():
        try:
            return json.loads(result.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"status": "execution_unknown", "applied": None}
    if _path(proposal_id, ".claimed").exists():
        return {"status": "execution_unknown", "applied": None}
    return {
        "status": "expired" if time.time() >= payload["expires_at"] else "pending",
        "applied": False,
        "proposal": payload["proposal"],
    }


@scrub_response
def pending():
    """Unexpired, unclaimed proposals for the host's approvals page, newest first."""
    if not PROPOSALS_DIR.is_dir():
        return []
    now = time.time()
    found = []
    for path in PROPOSALS_DIR.glob("*.json"):
        proposal_id = path.stem
        if not re.fullmatch(r"[a-p]{32}", proposal_id):
            continue
        try:
            if (
                _path(proposal_id, ".claimed").exists()
                or _path(proposal_id, ".result.json").exists()
            ):
                continue
            payload, created = _read(proposal_id)
            digest = _digest(payload)
            payload = _load(proposal_id, digest)
            if now >= payload["expires_at"]:
                continue
        except (OSError, ValueError, KeyError, TypeError):
            continue
        found.append(
            (
                created,
                {
                    "proposal_id": proposal_id,
                    "digest": digest,
                    "proposal": payload["proposal"],
                    "expires_at": payload["expires_at"],
                },
            )
        )
    found.sort(key=lambda item: item[0], reverse=True)
    return [item for _, item in found[:50]]


def _claim(proposal_id, payload):
    if time.time() >= payload["expires_at"]:
        raise ga4_admin.ConfirmationRequiredError("Proposal expired; request a new proposal.")
    try:
        _write_new(_path(proposal_id, ".claimed"), {"claimed": True})
    except FileExistsError:
        raise ga4_admin.ConfirmationRequiredError(
            "Proposal already consumed; inspect its status."
        ) from None


def _execute(proposal_id, payload):
    """Run each operation through its unchanged gate in order; stop at the first failure."""
    operations = payload["proposal"]["operations"]
    results = [
        {"operation": entry["operation"], "status": "not_attempted", "applied": False}
        for entry in operations
    ]
    try:
        for index, entry in enumerate(operations):

            def precondition(resolved, entry=entry):
                if time.time() >= payload["expires_at"]:
                    raise ga4_admin.ConfirmationRequiredError(
                        "Proposal expired while awaiting approval."
                    )
                if _canonical(resolved) != _canonical(entry):
                    raise ga4_admin.ConfirmationRequiredError(
                        "Resolved operation differs from the proposal."
                    )

            name = entry["operation"]
            results[index] = {"operation": name, "status": "execution_unknown", "applied": None}
            token = ga4_admin._WRITE_PRECONDITION.set(precondition)
            try:
                result = getattr(ga4_admin, name)(**entry["arguments"])
                results[index] = {
                    "operation": name,
                    "status": "applied",
                    "applied": True,
                    "result": result,
                }
            except ga4_admin.ConfirmationRequiredError as exc:
                results[index] = {
                    "operation": name,
                    "status": "cancelled",
                    "applied": False,
                    **error_result(exc),
                }
                break
            except Exception as exc:
                # A failed RPC may have reached the service. Never auto-replay it.
                results[index] = {
                    "operation": name,
                    "status": "execution_failed",
                    "applied": None,
                    **error_result(exc),
                }
                break
            finally:
                ga4_admin._WRITE_PRECONDITION.reset(token)
    finally:
        stopped = next((r for r in results if r["status"] != "applied"), None)
        if stopped is None:
            status = "applied"
        elif stopped["applied"] is None or results[0]["status"] != "applied":
            status = stopped["status"]
        else:
            status = "partial"
        outcome = {"status": status, "operations": results}
        _write_new(_path(proposal_id, ".result.json"), scrub_pii(outcome))
    return outcome


@scrub_response
def approve(proposal_id, digest):
    """Terminal path: consume one proposal, then ask y/N once per operation."""
    payload = _load(proposal_id, digest)
    if not sys.stdin.isatty():
        raise ga4_admin.ConfirmationRequiredError(
            "Approval requires the user's interactive terminal."
        )
    _claim(proposal_id, payload)
    return _execute(proposal_id, payload)


@scrub_response
def approve_by_host(proposal_id, digest):
    """Connector approvals page only, after the owner's login. Never an MCP tool."""
    payload = _load(proposal_id, digest)
    _claim(proposal_id, payload)
    token = ga4_admin._HOST_APPROVED.set(True)
    try:
        return _execute(proposal_id, payload)
    finally:
        ga4_admin._HOST_APPROVED.reset(token)


def main():
    parser = argparse.ArgumentParser(description="Approve one saved GA4 Admin proposal")
    actions = parser.add_mutually_exclusive_group(required=True)
    actions.add_argument("--approve", metavar="PROPOSAL_ID")
    actions.add_argument("--status", metavar="PROPOSAL_ID")
    parser.add_argument("--digest", required=True)
    args = parser.parse_args()
    try:
        result = (
            approve(args.approve, args.digest)
            if args.approve
            else proposal_status(args.status, args.digest)
        )
    except Exception as exc:
        print(json.dumps(error_result(exc)), file=sys.stderr)
        return 1
    print(json.dumps(scrub_pii(result), indent=2))
    return 1 if args.approve and result["status"] != "applied" else 0


if __name__ == "__main__":
    raise SystemExit(main())
