# Run Lifecycle

The controller is the deterministic Python harness plus a semantic decision layer.
It invokes OpenCode agents, records artifacts, and stops when required evidence is
missing. DeepSeek is the model provider behind those agents, not the agent runtime.

Default run sequence:

1. CI writers when the objective needs workflow coverage.
2. `aggressive-designer`, `conservative-designer`, and `genius`.
3. `aufheben-designer`.
4. `implementer` only when a contract is produced.
5. Reviewer profiles when configured.
6. Local checks.
7. PR creation.
8. Merge gate.

Runtime artifacts belong under `.agent-runs/<run_id>/` and must not be committed.
