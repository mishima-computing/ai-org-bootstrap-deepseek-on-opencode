# DeepSeek Bootstrap

Use this when starting an AI Org run with OpenCode agents backed by DeepSeek
or a DeepSeek-compatible mock endpoint.

1. Confirm objective, target repo, branch, and non-goals.
2. Create `.agent-runs/<run_id>/` in the target repo and keep it ignored.
3. Read `registry/runtime-registry.yaml` from this pack.
4. Invoke only OpenCode agents from `.opencode/agents/*.md`.
5. Route model calls through `opencode.json`; set `DEEPSEEK_API_BASE_URL` to
   the live endpoint or to `scripts/mock_deepseek_server.py`.
6. Validate each role output against its schema before forwarding.
7. Let `aufheben-designer` produce the only implementation contract.
8. Let `implementer` edit only files allowed by that contract.
9. Run requested checks and deterministic pack gates.
10. Open a PR.
11. Merge only through `aob merge-gate` or `scripts/merge-gate.py`.

Agents do not adopt work. Adoption belongs to the human or repository process.
