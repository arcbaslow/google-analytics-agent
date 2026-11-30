import inspect
import json
import os
import threading
import time
from unittest.mock import Mock

import ga4_admin
import ga4_approval as approval
import ga4_mcp
import pytest
from test_ga4_write_confirmation import WRITES

KEY_EVENT = {"operation": "delete_key_event", "arguments": {"name": "properties/123/keyEvents/1"}}


@pytest.fixture(autouse=True)
def isolated_proposals(monkeypatch, tmp_path):
    monkeypatch.setattr(approval, "PROPOSALS_DIR", tmp_path / "proposals")
    monkeypatch.setattr(ga4_admin.sys.stdin, "isatty", lambda: True)


def create_proposal():
    return approval.propose("delete_key_event", {"name": "properties/123/keyEvents/1"})


def key_event_ops(count):
    return [
        {"operation": "delete_key_event", "arguments": {"name": f"properties/123/keyEvents/{i}"}}
        for i in range(1, count + 1)
    ]


@pytest.fixture
def client(monkeypatch):
    client = Mock()
    monkeypatch.setattr(ga4_admin, "_get_admin_client", lambda **kw: client)
    monkeypatch.setattr(ga4_admin, "_get_admin_alpha_client", lambda **kw: client)
    monkeypatch.setattr(ga4_admin, "list_key_events", lambda *a, **kw: [])
    monkeypatch.setattr(ga4_admin, "_proto_to_dict", lambda _: {"ok": True})
    return client


@pytest.mark.parametrize("operation,args", WRITES)
def test_all_operations_bind_defaults_then_require_one_prompt(monkeypatch, client, operation, args):
    bound = inspect.signature(getattr(ga4_admin, operation)).bind(*args)
    proposal = ga4_mcp.propose_admin_write(operation, dict(bound.arguments))
    assert proposal["applied"] is False and client.method_calls == []
    assert proposal["proposal"]["operations"][0]["operation"] == operation
    prompt = Mock(return_value="y")
    monkeypatch.setattr("builtins.input", prompt)
    result = approval.approve(proposal["proposal_id"], proposal["digest"])
    assert result["status"] == "applied" and result["operations"][0]["applied"] is True
    prompt.assert_called_once_with()
    assert len(client.method_calls) == 1
    status = ga4_mcp.admin_proposal_status(proposal["proposal_id"], proposal["digest"])
    assert status["status"] == "applied"
    with pytest.raises(ga4_admin.ConfirmationRequiredError, match="consumed"):
        approval.approve(proposal["proposal_id"], proposal["digest"])
    assert len(client.method_calls) == 1


@pytest.mark.parametrize("answer", ["n", "", "yes"])
def test_refusal_consumes_proposal_without_client_access(monkeypatch, answer):
    proposal = create_proposal()
    factory = Mock()
    monkeypatch.setattr(ga4_admin, "_get_admin_client", factory)
    monkeypatch.setattr("builtins.input", lambda: answer)
    assert approval.approve(proposal["proposal_id"], proposal["digest"])["status"] == "cancelled"
    assert (
        approval.proposal_status(proposal["proposal_id"], proposal["digest"])["status"]
        == "cancelled"
    )
    factory.assert_not_called()


def test_terminal_asks_per_operation_and_stops_at_refusal(monkeypatch, client):
    proposal = approval.propose(operations=key_event_ops(3))
    monkeypatch.setattr("builtins.input", Mock(side_effect=["y", "n"]))
    out = approval.approve(proposal["proposal_id"], proposal["digest"])
    assert out["status"] == "partial"
    assert [op["status"] for op in out["operations"]] == ["applied", "cancelled", "not_attempted"]
    assert client.delete_key_event.call_count == 1


def test_expiry_is_checked_again_after_human_prompt(monkeypatch):
    clock = [100.0]
    monkeypatch.setattr(approval.time, "time", lambda: clock[0])
    proposal = create_proposal()
    factory = Mock()
    monkeypatch.setattr(ga4_admin, "_get_admin_client", factory)

    def answer():
        clock[0] = proposal["expires_at"]
        return "y"

    monkeypatch.setattr("builtins.input", answer)
    out = approval.approve(proposal["proposal_id"], proposal["digest"])
    assert out["status"] == "cancelled" and "expired" in out["operations"][0]["message"]
    factory.assert_not_called()


def test_tampering_fails_digest_check(monkeypatch):
    proposal = create_proposal()
    path = approval._path(proposal["proposal_id"])
    payload = json.loads(path.read_text())
    payload["proposal"]["operations"][0]["arguments"]["name"] = "properties/999/keyEvents/1"
    path.write_text(json.dumps(payload))
    with pytest.raises(ValueError, match="digest"):
        approval.approve(proposal["proposal_id"], proposal["digest"])
    with pytest.raises(ValueError, match="digest"):
        approval.approve_by_host(proposal["proposal_id"], proposal["digest"])


def test_stdio_cannot_claim_or_approve(monkeypatch):
    proposal = create_proposal()
    monkeypatch.setattr(ga4_admin.sys.stdin, "isatty", lambda: False)
    prompt = Mock()
    monkeypatch.setattr("builtins.input", prompt)
    with pytest.raises(ga4_admin.ConfirmationRequiredError):
        approval.approve(proposal["proposal_id"], proposal["digest"])
    prompt.assert_not_called()
    assert (
        approval.proposal_status(proposal["proposal_id"], proposal["digest"])["status"] == "pending"
    )


def test_failure_is_not_reported_as_definitely_unapplied(monkeypatch, client):
    proposal = create_proposal()
    client.delete_key_event.side_effect = RuntimeError("connection lost person@example.com")
    monkeypatch.setattr("builtins.input", lambda: "y")
    assert approval.approve(proposal["proposal_id"], proposal["digest"])["status"] == (
        "execution_failed"
    )
    out = approval.proposal_status(proposal["proposal_id"], proposal["digest"])
    assert out["operations"][0]["applied"] is None and "person@example.com" not in str(out)


@pytest.mark.parametrize(
    "operation,args,ttl",
    [
        ("get_property_details", {"property_id": "123"}, 300),
        ("delete_key_event", {"name": "properties/123/keyEvents/1"}, 0),
        ("delete_key_event", {"resource": "properties/123/keyEvents/1"}, 300),
        (
            "create_audience",
            {"property_id": "123", "definition": {"display_name": "person@example.com"}},
            300,
        ),
    ],
)
def test_invalid_or_sensitive_proposals_are_not_saved(operation, args, ttl):
    with pytest.raises(ValueError):
        approval.propose(operation, args, ttl)
    assert not approval.PROPOSALS_DIR.exists()


@pytest.mark.parametrize(
    "operations,match",
    [
        ([], "1 to 10"),
        (key_event_ops(11), "1 to 10"),
        ({"operation": "delete_key_event"}, "1 to 10"),
        ([KEY_EVENT, {"operation": "delete_key_event"}], r"operations\[1\]"),
        ([KEY_EVENT, {**KEY_EVENT, "confirm": True}], r"operations\[1\]"),
        ([KEY_EVENT, {"operation": "get_property_details", "arguments": {}}], r"operations\[1\]"),
        ([KEY_EVENT, {"operation": "delete_key_event", "arguments": []}], r"operations\[1\]"),
        ([KEY_EVENT, {"operation": "delete_key_event", "arguments": {}}], r"operations\[1\]"),
        (
            [
                KEY_EVENT,
                {
                    "operation": "create_audience",
                    "arguments": {"property_id": "123", "definition": {"x": "a@example.com"}},
                },
            ],
            "sensitive",
        ),
        (
            [
                {
                    "operation": "update_audience_metadata",
                    "arguments": {
                        "audience_name": "properties/1/audiences/1",
                        "display_name": "x" * 7000,
                    },
                }
            ]
            * 10,
            "64 KB",
        ),
    ],
)
def test_each_operation_entry_is_validated(operations, match):
    with pytest.raises(ValueError, match=match):
        approval.propose(operations=operations)
    assert not approval.PROPOSALS_DIR.exists()


def test_operation_and_operations_are_exclusive():
    for kwargs in ({}, {"operation": "delete_key_event", "operations": [KEY_EVENT]}):
        with pytest.raises(ValueError, match="either"):
            approval.propose(**kwargs)


def test_single_operation_is_a_list_of_one():
    proposal = create_proposal()
    assert approval.propose(operations=[KEY_EVENT])["proposal"] == proposal["proposal"]
    assert len(approval.propose(operations=key_event_ops(10))["proposal"]["operations"]) == 10


def test_expired_proposal_and_invalid_identifiers(monkeypatch):
    proposal = create_proposal()
    monkeypatch.setattr(approval.time, "time", lambda: proposal["expires_at"])
    assert (
        approval.proposal_status(proposal["proposal_id"], proposal["digest"])["status"] == "expired"
    )
    with pytest.raises(ga4_admin.ConfirmationRequiredError, match="expired"):
        approval.approve(proposal["proposal_id"], proposal["digest"])
    with pytest.raises(ga4_admin.ConfirmationRequiredError, match="expired"):
        approval.approve_by_host(proposal["proposal_id"], proposal["digest"])
    with pytest.raises(ValueError, match="identifier"):
        approval.proposal_status("../outside", proposal["digest"])
    with pytest.raises(ValueError, match="digest"):
        approval.proposal_status(proposal["proposal_id"], "bad")


def test_changed_resolved_operation_cannot_use_old_approval(monkeypatch):
    proposal = create_proposal()
    monkeypatch.setattr(ga4_admin, "delete_key_event", ga4_admin.archive_custom_dimension)
    monkeypatch.setattr("builtins.input", lambda: "y")
    factory = Mock()
    monkeypatch.setattr(ga4_admin, "_get_admin_client", factory)
    out = approval.approve(proposal["proposal_id"], proposal["digest"])
    assert "differs" in out["operations"][0]["message"]
    factory.assert_not_called()


def test_claimed_without_result_is_unknown_and_cli_can_inspect(monkeypatch, capsys):
    proposal = create_proposal()
    approval._write_new(approval._path(proposal["proposal_id"], ".claimed"), {})
    monkeypatch.setattr(
        approval.sys,
        "argv",
        ["ga4_approval", "--status", proposal["proposal_id"], "--digest", proposal["digest"]],
    )
    assert approval.main() == 0
    assert json.loads(capsys.readouterr().out)["applied"] is None


@pytest.mark.parametrize("answer,code", [("y", 0), ("n", 1)])
def test_cli_approve_exit_code_follows_outcome(monkeypatch, capsys, client, answer, code):
    proposal = create_proposal()
    monkeypatch.setattr("builtins.input", lambda: answer)
    monkeypatch.setattr(
        approval.sys,
        "argv",
        ["ga4_approval", "--approve", proposal["proposal_id"], "--digest", proposal["digest"]],
    )
    assert approval.main() == code


def test_pending_lists_only_open_proposals_newest_first(monkeypatch):
    assert approval.pending() == []
    claimed, done, expired, older, newer = (create_proposal() for _ in range(5))
    approval._write_new(approval._path(claimed["proposal_id"], ".claimed"), {})
    approval._write_new(approval._path(done["proposal_id"], ".result.json"), {})
    path = approval._path(expired["proposal_id"])
    payload = json.loads(path.read_text())
    payload["expires_at"] = 0
    path.write_text(json.dumps(payload))
    os.utime(approval._path(older["proposal_id"]), (time.time() - 10,) * 2)
    (approval.PROPOSALS_DIR / "notes.json").write_text("{}")
    (approval.PROPOSALS_DIR / ("a" * 32 + ".json")).write_text("not json")
    listed = approval.pending()
    assert [p["proposal_id"] for p in listed] == [newer["proposal_id"], older["proposal_id"]]
    assert listed[0] == {
        "proposal_id": newer["proposal_id"],
        "digest": newer["digest"],
        "proposal": newer["proposal"],
        "expires_at": newer["expires_at"],
    }


def test_pending_is_capped_at_fifty():
    for _ in range(52):
        create_proposal()
    assert len(approval.pending()) == 50


def test_host_applies_in_order_without_tty_or_prompt(monkeypatch, client):
    monkeypatch.setattr(ga4_admin.sys.stdin, "isatty", lambda: False)
    prompt = Mock()
    monkeypatch.setattr("builtins.input", prompt)
    proposal = approval.propose(operations=key_event_ops(3))
    out = approval.approve_by_host(proposal["proposal_id"], proposal["digest"])
    assert out["status"] == "applied"
    assert [op["applied"] for op in out["operations"]] == [True, True, True]
    names = [c.kwargs["name"] for c in client.delete_key_event.call_args_list]
    assert names == [f"properties/123/keyEvents/{i}" for i in (1, 2, 3)]
    prompt.assert_not_called()
    assert approval.proposal_status(proposal["proposal_id"], proposal["digest"]) == out
    assert ga4_admin._HOST_APPROVED.get() is False
    with pytest.raises(ga4_admin.ConfirmationRequiredError, match="consumed"):
        approval.approve_by_host(proposal["proposal_id"], proposal["digest"])
    assert client.delete_key_event.call_count == 3


def test_host_stops_at_first_failure_with_per_operation_results(client):
    client.delete_key_event.side_effect = [None, RuntimeError("boom"), None]
    proposal = approval.propose(operations=key_event_ops(3))
    out = approval.approve_by_host(proposal["proposal_id"], proposal["digest"])
    assert out["status"] == "execution_failed"
    assert [(op["status"], op["applied"]) for op in out["operations"]] == [
        ("applied", True),
        ("execution_failed", None),
        ("not_attempted", False),
    ]
    assert client.delete_key_event.call_count == 2
    saved = json.loads(approval._path(proposal["proposal_id"], ".result.json").read_text())
    assert saved == out


def test_host_first_failure_reports_its_status(client):
    client.delete_key_event.side_effect = RuntimeError("boom")
    proposal = approval.propose(operations=key_event_ops(2))
    out = approval.approve_by_host(proposal["proposal_id"], proposal["digest"])
    assert out["status"] == "execution_failed"


def test_host_wrong_digest_is_refused_without_claim(client):
    proposal = create_proposal()
    with pytest.raises(ValueError, match="digest"):
        approval.approve_by_host(proposal["proposal_id"], "a" * 64)
    assert not approval._path(proposal["proposal_id"], ".claimed").exists()
    assert client.method_calls == []


def test_host_precondition_is_enforced_per_operation(monkeypatch, client):
    clock = [100.0]
    monkeypatch.setattr(approval.time, "time", lambda: clock[0])
    proposal = approval.propose(operations=key_event_ops(2))

    def first(**kwargs):
        clock[0] = proposal["expires_at"]

    client.delete_key_event.side_effect = first
    out = approval.approve_by_host(proposal["proposal_id"], proposal["digest"])
    assert [op["status"] for op in out["operations"]] == ["applied", "cancelled"]
    assert "expired" in out["operations"][1]["message"]
    assert client.delete_key_event.call_count == 1


def test_host_changed_resolved_operation_is_cancelled(monkeypatch, client):
    proposal = create_proposal()
    monkeypatch.setattr(ga4_admin, "delete_key_event", ga4_admin.archive_custom_dimension)
    out = approval.approve_by_host(proposal["proposal_id"], proposal["digest"])
    assert out["status"] == "cancelled" and "differs" in out["operations"][0]["message"]
    assert client.method_calls == []


def test_concurrent_host_approvals_execute_once(client):
    proposal = create_proposal()
    entered, release = threading.Event(), threading.Event()

    def slow(**kwargs):
        entered.set()
        release.wait(5)

    client.delete_key_event.side_effect = slow
    outcomes = []
    first = threading.Thread(
        target=lambda: outcomes.append(
            approval.approve_by_host(proposal["proposal_id"], proposal["digest"])
        )
    )
    first.start()
    assert entered.wait(5)
    with pytest.raises(ga4_admin.ConfirmationRequiredError, match="consumed"):
        approval.approve_by_host(proposal["proposal_id"], proposal["digest"])
    release.set()
    first.join(5)
    assert outcomes[0]["status"] == "applied"
    assert client.delete_key_event.call_count == 1


def test_wrapper_needs_host_context_or_tty(monkeypatch, client):
    monkeypatch.setattr(ga4_admin.sys.stdin, "isatty", lambda: False)
    prompt = Mock()
    monkeypatch.setattr("builtins.input", prompt)
    with pytest.raises(ga4_admin.ConfirmationRequiredError, match="interactive terminal"):
        ga4_admin.delete_key_event("properties/123/keyEvents/1")
    monkeypatch.setattr(ga4_admin.sys.stdin, "isatty", lambda: True)
    prompt.return_value = "n"
    with pytest.raises(ga4_admin.ConfirmationRequiredError, match="cancelled"):
        ga4_admin.delete_key_event("properties/123/keyEvents/1")
    assert client.method_calls == []
    token = ga4_admin._HOST_APPROVED.set(True)
    try:
        ga4_admin.delete_key_event("properties/123/keyEvents/1")
    finally:
        ga4_admin._HOST_APPROVED.reset(token)
    prompt.assert_called_once_with()
    assert client.delete_key_event.call_count == 1


def test_host_context_does_not_leak_to_other_threads(monkeypatch, client):
    monkeypatch.setattr(ga4_admin.sys.stdin, "isatty", lambda: False)
    errors = []

    def other_thread():
        try:
            ga4_admin.delete_key_event("properties/123/keyEvents/2")
        except ga4_admin.ConfirmationRequiredError as exc:
            errors.append(exc)

    token = ga4_admin._HOST_APPROVED.set(True)
    try:
        worker = threading.Thread(target=other_thread)
        worker.start()
        worker.join(5)
    finally:
        ga4_admin._HOST_APPROVED.reset(token)
    assert len(errors) == 1 and client.method_calls == []


def _reachable_names(fn):
    names = set(fn.__code__.co_names)
    for const in fn.__code__.co_consts:
        if inspect.iscode(const):
            names |= set(const.co_names)
    return names


def test_no_mcp_tool_reaches_host_approval():
    assert "approve_by_host" not in inspect.getsource(ga4_mcp)
    tools = ga4_mcp.mcp._tool_manager.list_tools()
    assert tools and all(t.name != "approve_by_host" for t in tools)
    for tool in tools:
        fn = inspect.unwrap(tool.fn)
        names = _reachable_names(fn)
        assert not names & {"approve_by_host", "approve", "_execute", "_HOST_APPROVED"}, tool.name
        params = inspect.signature(tool.fn).parameters
        assert "approve" not in params and "host" not in params


def test_mcp_propose_returns_approval_url_when_host_set_it(monkeypatch):
    monkeypatch.setattr(ga4_mcp, "APPROVAL_URL", "https://mcp.example.test/google/approvals")
    out = ga4_mcp.propose_admin_write(operations=key_event_ops(2))
    assert out["approval_url"] == "https://mcp.example.test/google/approvals"
    assert "approval_command" not in out and "Do not approve" in out["instruction"]
    assert len(out["proposal"]["operations"]) == 2
    monkeypatch.setattr(ga4_mcp, "APPROVAL_URL", None)
    out = ga4_mcp.propose_admin_write("delete_key_event", KEY_EVENT["arguments"])
    assert "approval_url" not in out and out["approval_command"].startswith("python ")


def write_payload(proposal, expires_in=300):
    proposal_id = approval._opaque(os.urandom(16))
    payload = {"id": proposal_id, "proposal": proposal, "expires_at": time.time() + expires_in}
    approval.PROPOSALS_DIR.mkdir(parents=True, exist_ok=True)
    approval._path(proposal_id).write_text(json.dumps(payload))
    return proposal_id, approval._digest(payload)


@pytest.mark.parametrize(
    "proposal",
    [
        {"operations": key_event_ops(11)},
        {
            "operations": [
                {
                    "operation": "update_audience_metadata",
                    "arguments": {
                        "audience_name": "properties/123/audiences/1",
                        "display_name": "a@example.com",
                        "description": None,
                    },
                }
            ]
        },
        {
            "operations": [
                {
                    "operation": "update_audience_metadata",
                    "arguments": {
                        "audience_name": "properties/123/audiences/1",
                        "display_name": "x",
                    },
                }
            ]
        },
        {"operations": [KEY_EVENT], "note": "extra"},
        {
            "operations": [
                KEY_EVENT,
                {
                    "operation": "create_key_event",
                    "arguments": {
                        "property_id": "999",
                        "event_name": "lead",
                        "counting_method": "ONCE_PER_EVENT",
                    },
                },
            ]
        },
        {"operation": "get_property_details", "arguments": {"property_id": "123"}},
        None,
    ],
)
def test_files_not_written_by_propose_are_rejected_and_skipped(client, proposal):
    proposal_id, digest = write_payload(proposal)
    assert approval.pending() == []
    with pytest.raises(ValueError):
        approval.approve_by_host(proposal_id, digest)
    assert client.method_calls == []


def test_pending_skips_symlinks_and_unreadable_files(monkeypatch):
    linked, claimed_link, unreadable, good = (create_proposal() for _ in range(4))
    approval._write_new(approval._path(claimed_link["proposal_id"], ".claimed"), {})
    links = {linked["proposal_id"] + ".json", claimed_link["proposal_id"] + ".claimed"}
    real_is_symlink = approval.Path.is_symlink
    monkeypatch.setattr(
        approval.Path, "is_symlink", lambda self: self.name in links or real_is_symlink(self)
    )
    real_stat = approval.Path.stat

    def stat(self, **kwargs):
        if self.name == unreadable["proposal_id"] + ".json":
            raise OSError("gone")
        return real_stat(self, **kwargs)

    monkeypatch.setattr(approval.Path, "stat", stat)
    assert [p["proposal_id"] for p in approval.pending()] == [good["proposal_id"]]


def test_mixed_properties_are_rejected():
    other = {"operation": "delete_key_event", "arguments": {"name": "properties/9/keyEvents/1"}}
    with pytest.raises(ValueError, match="one property"):
        approval.propose(operations=[KEY_EVENT, other])
    same = {"operation": "create_key_event", "arguments": {"property_id": "123", "event_name": "x"}}
    assert len(approval.propose(operations=[KEY_EVENT, same])["proposal"]["operations"]) == 2


LEGACY = {"operation": "delete_key_event", "arguments": {"name": "properties/123/keyEvents/1"}}


def test_legacy_proposal_status_with_and_without_result():
    proposal_id, digest = write_payload(LEGACY)
    assert approval.proposal_status(proposal_id, digest)["proposal"] == {"operations": [LEGACY]}
    receipt = {"status": "applied", "applied": True, "result": None}
    approval._write_new(approval._path(proposal_id, ".result.json"), receipt)
    assert ga4_mcp.admin_proposal_status(proposal_id, digest) == receipt


def test_pending_legacy_proposal_can_still_be_approved(monkeypatch, client):
    proposal_id, digest = write_payload(LEGACY)
    assert [p["proposal_id"] for p in approval.pending()] == [proposal_id]
    out = approval.approve_by_host(proposal_id, digest)
    assert out["status"] == "applied" and client.delete_key_event.call_count == 1
    terminal_id, terminal_digest = write_payload(LEGACY)
    monkeypatch.setattr("builtins.input", lambda: "y")
    assert approval.approve(terminal_id, terminal_digest)["status"] == "applied"


@pytest.mark.parametrize(
    "content",
    ["[]", "null", '"x"', "1", "[" * 5000 + "]" * 5000, " " * 68001, "{"],
    ids=["list", "null", "string", "number", "deep", "oversize", "truncated"],
)
def test_malformed_files_are_invalid_and_skipped(content):
    good = create_proposal()
    proposal_id = approval._opaque(os.urandom(16))
    approval._path(proposal_id).write_text(content)
    assert [p["proposal_id"] for p in approval.pending()] == [good["proposal_id"]]
    with pytest.raises(ValueError):
        approval.proposal_status(proposal_id, "a" * 64)


def test_deeply_nested_argument_is_invalid_and_skipped(client):
    good = create_proposal()
    proposal_id = approval._opaque(os.urandom(16))
    nested = "[" * 1200 + "]" * 1200
    approval._path(proposal_id).write_text(
        '{"id": "%s", "expires_at": %f, "proposal": {"operations": [{"operation": "delete_key_event",'
        ' "arguments": {"name": %s}}]}}' % (proposal_id, time.time() + 300, nested)
    )
    assert [p["proposal_id"] for p in approval.pending()] == [good["proposal_id"]]
    with pytest.raises(ValueError):
        approval.proposal_status(proposal_id, "a" * 64)


def test_full_900_second_proposal_is_listed(client):
    proposed = approval.propose(KEY_EVENT["operation"], KEY_EVENT["arguments"], 900)
    assert proposed["proposal_id"] in [p["proposal_id"] for p in approval.pending()]


def test_expiry_beyond_900_seconds_after_save_is_refused(client):
    proposal_id, digest = write_payload({"operations": [KEY_EVENT]}, expires_in=2000)
    assert approval.pending() == []
    with pytest.raises(ValueError, match="900 seconds"):
        approval.approve_by_host(proposal_id, digest)
    proposal_id, digest = write_payload({"operations": [KEY_EVENT]}, expires_in=600)
    assert approval.approve_by_host(proposal_id, digest)["status"] == "applied"
