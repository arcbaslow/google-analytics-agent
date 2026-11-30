# Admin proposals and owner approval

MCP can prepare writes without performing them. Call `propose_admin_write`
with one Admin adapter operation name and its Python keyword arguments, or
with `operations`, a list of 1 to 10 such entries. The supported names are
listed in `ga4_approval.OPERATIONS`; each represents one existing writer.
For example:

```json
{"operation":"create_key_event","arguments":{"property_id":"123","event_name":"qualified_lead"}}
```

```json
{"operations":[
  {"operation":"create_custom_dimension","arguments":{"property_id":"123","parameter_name":"plan","display_name":"Plan","scope":"EVENT"}},
  {"operation":"create_key_event","arguments":{"property_id":"123","event_name":"qualified_lead"}}
]}
```

Every entry is bound and validated separately; an error names its index.
All operations in one proposal must target the same property. The stored
proposal always holds a list, so a single operation is a list of one;
proposals saved before multi-operation support are read as a list of one. The result contains the resolved operations, proposal ID, digest and
expiry, plus how the owner approves:

- When the connector hosts the toolkit, the result carries `approval_url`
  (`<issuer>/approvals`). The owner opens that page, signs in with the
  connector's login, reviews the pending proposals and approves one. The
  connector sets `ga4_mcp.APPROVAL_URL` when it registers the tools and calls
  `ga4_approval.approve_by_host(proposal_id, digest)` from the page. That
  function is not an MCP tool and no tool can reach it.
- Otherwise the result carries an `approval_command`. The owner runs it in
  their own terminal, reviews each printed operation and answers `y/N` for
  each one.

Only the owner approves. An agent must not approve on the page, run the
command or type the answer on the owner's behalf. MCP has no proposal
execution tool. Existing `confirm=true` arguments cannot replace approval.

The default lifetime is five minutes; `expires_seconds` accepts 30 to 900.
The PII check, the 64 KB size limit, the one-property rule and the expiry
apply to the whole proposal. Every read of a saved file re-applies these
checks, so a file not written by `propose_admin_write` is refused and left
off the approvals page. Approval checks the digest before claiming the proposal, then
checks each resolved operation and the expiry again right before its call.
Each proposal is consumed once, including refusal or failure, and two
concurrent approvals execute it at most once. Operations run in order and
stop at the first failure; the rest are `not_attempted`. Nothing is rolled
back. A changed target or payload needs a new proposal. A failed or
interrupted RPC may have reached Google: inspect the property before deciding
whether to propose another write.

Use MCP `admin_proposal_status(proposal_id, digest)` or the CLI
`ga4_approval.py --status ID --digest DIGEST` to inspect the outcome:
`status` is `applied`, `partial` (some applied, then a definite refusal),
`cancelled`, `execution_failed` or `execution_unknown` (the last two whenever
an operation may have reached Google), and `operations` lists each operation's `status` and
`applied`. `applied: null` means that outcome is unknown, not that the write
failed to reach the property. Proposals contain no credentials and are stored
under `~/.claude/ga4-proposals/`. Inputs changed by the PII scrubber are
rejected before storage so the approval view cannot hide a sensitive
argument.

Proposal files and outcome receipts remain for local review. The directory
inherits the user's filesystem protections; this is not a security boundary
against another process that controls the same user account. It does prevent
MCP callers from supplying an approval boolean, reusing a consumed proposal,
or executing a changed proposal under the original digest.

## Decision log

2026-11-30, owner: proposals are approved by the owner on the connector's
approvals page behind the connector's login instead of a terminal `y/N` on
the server. Only the owner approves; the agent never does. One proposal may
carry up to 10 operations. The terminal `y/N` stays for CLI use.
