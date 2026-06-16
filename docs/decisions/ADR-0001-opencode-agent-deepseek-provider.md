# ADR-0001: OpenCode Agent, DeepSeek Provider

## Status

Accepted.

## Decision

This rebuild uses OpenCode as the agent runtime and DeepSeek as the model
provider. DeepSeek is API-compatible with the chat-completions style provider
surface, but it is not itself a repository-editing coding agent.

The agent surface is therefore:

- `.opencode/agents/*.md` for role-specific prompts, modes, and permissions.
- `opencode.json` for provider/model wiring.
- `scripts/mock_deepseek_server.py` for local provider wiring before live API use.
- `scripts/carrier_harness.py` for deterministic `opencode run` invocation,
  timeout/retry, output capture, and scope enforcement.

## Consequences

- The runtime registry maps every role to `.opencode/agents/*.md`.
- Validation fails on foreign carrier residue or stale adapter paths.
- Live and mock runs use the same OpenCode provider surface; switching from mock
  to live is an environment change, not a role-contract rewrite.
- DeepSeek model identity must not be mistaken for agent authority. Tool access,
  file edits, shell use, and subagent behavior belong to OpenCode configuration
  and the Python harness.
