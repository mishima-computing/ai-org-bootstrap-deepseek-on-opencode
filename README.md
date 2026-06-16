# AI Org Bootstrap DeepSeek

Public DeepSeek-backed operating kit for repo work under `mishima-computing`.

This repository is not a multi-carrier prompt pack. It is the DeepSeek API edition
of AI Org Bootstrap: OpenCode agents, DeepSeek model routing, schema-gated handoffs,
deterministic validation, a local mock server, and one merge-gate path.

## Operating Model

DeepSeek is the model provider, not the agent runtime. OpenCode is the selected
agent runtime, and the deterministic Python controller owns orchestration,
scope, evidence, and gates. Specialized OpenCode agents backed by DeepSeek
models produce bounded artifacts:

| Agent | Role |
| --- | --- |
| `aggressive-designer` | pressure-tests scope, sequencing, and hidden assumptions |
| `conservative-designer` | preserves repo continuity, CI, dependencies, and rollback paths |
| `genius` | evidence-gated outside insight after local substrate intake |
| `aufheben-designer` | synthesizes design tension into one implementation contract |
| `implementer` | edits only files allowed by the implementation contract |
| `linon` | read-only adversarial CODE verifier (NN1–NN4 + RED tests) before PR |
| `stefan` | read-only aesthetic verifier for human-facing surfaces (design counterpart to Linon) |
| `functional-ci-action-writer` | wires existing functional checks into Actions |
| `security-ci-action-writer` | wires security checks into Actions without secrets or app edits |
| `nonfunctional-ci-action-writer` | wires existing nonfunctional checks into Actions |

The roster is 10 agents. `linon` and `stefan` are the verifier pair: Linon judges code,
Stefan judges design on rendered pixels. Both return findings that drive re-implementation;
neither claims adoption, and the owner taste-gate is final for aesthetics.

Human adoption remains outside the agents. Agents produce evidence, contracts,
patches, reviews, and gate reports; humans or repository policy decide adoption.

## Controller: semantic core + deterministic harness

The controller is two things. The **semantic core** (authoring contracts, synthesizing design
tension, judging the deliverable) needs an LLM. The **mechanical harness** must be right every
time, so it is code, not prompt:

```sh
# Run against a live DeepSeek-compatible endpoint.
export DEEPSEEK_API_BASE_URL=https://api.deepseek.com/v1
export DEEPSEEK_API_KEY=<key>
python3 scripts/carrier_harness.py run --repo . --agent implementer \
    --sandbox workspace-write --prompt-file <contract> --allowed "demos/**"

# Or wire OpenCode to the local mock first.
python3 scripts/mock_deepseek_server.py --port 8765
DEEPSEEK_API_BASE_URL=http://127.0.0.1:8765/v1 DEEPSEEK_API_KEY=mock \
    python3 scripts/carrier_harness.py run --repo . --agent linon \
    --sandbox read-only --prompt "Return a tiny JSON object."

python3 scripts/carrier_harness.py --self-test
```

`scripts/carrier_harness.py` owns the single OpenCode carrier subprocess boundary and enforces
`bootstrap/carrier-discipline.md` and invocation rules as code: stdin closed, `opencode run`
flags pinned, timeout/retry bounded, stdout/stderr captured, and post-run scope checked.

## Package

The installable artifact lives at `packages/deepseek-org-bootstrap` and exposes:

```sh
aob validate
aob registry check
aob merge-gate <pr> --repo <owner/name> --out .agent-runs/<run>/gates/merge-gate.json
```

For source checkout validation:

```sh
python3 scripts/validate-bootstrap-pack.py
python3 -m unittest discover -s packages/deepseek-org-bootstrap/tests
```

## Source Of Truth

- `registry/runtime-registry.yaml`: role, adapter, schema, write scope, and output target map.
- `roles/*.md`: human-readable role contracts.
- `opencode.json`: DeepSeek provider wiring for OpenCode; set `DEEPSEEK_API_BASE_URL`
  to either the live API or `scripts/mock_deepseek_server.py`.
- `.opencode/agents/*.md`: OpenCode agent definitions and permissions.
- `schemas/*.json`: handoff and report validity.
- `scripts/merge-gate.py`: sole merge path.
- `scripts/carrier_harness.py`: deterministic carrier launcher + scope enforcement.
- `scripts/verify-linon-packet.py`, `scripts/stefan-aesthetic-review.py`, `scripts/measure-result-screen.py`: verifier instruments (code / aesthetics / rendered-pixel measurement).
- `THIRD_PARTY_NOTICES.md`: MIT attribution for Stefan's aesthetic libraries.
- `packages/deepseek-org-bootstrap`: importable deterministic runtime.

## Hard Boundary

This repository is OpenCode-agent + DeepSeek-provider only. It must not contain
foreign carrier directories, invocation procedures, adapters, or fallback instructions.
