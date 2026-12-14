# CLAUDE.md

@AGENTS.md

## Claude Code

- `skills/ga4/SKILL.md` is the only skill. It exposes `/ga4 <command>` and reads the matching file in
  `skills/ga4/commands/`; some commands go straight to a subagent in `agents/`.
- For a one-off question that maps to a single script flag, run the script through Bash instead of
  spawning a subagent.
