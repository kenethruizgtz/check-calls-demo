# Check-call voice agent for freight tracking

[![tests](https://github.com/kenethruizgtz/check-calls-demo/actions/workflows/tests.yml/badge.svg)](https://github.com/kenethruizgtz/check-calls-demo/actions/workflows/tests.yml)
![python](https://img.shields.io/badge/python-3.12-blue)
![license](https://img.shields.io/badge/license-MIT-green)

> [Versión en español](README.es.md)

An agent that calls the driver of each load in transit and finds out three things: where they are, when they'll arrive and whether there's any incident. It records the answer in a database and the dashboard shows the latest call per load.

- **Voice.** Runs in the browser with the Web Speech API: the agent speaks out loud and you answer through the mic. It isn't wired to real telephony; that needs a SIP provider, and the agent logic wouldn't change.
- **The model only talks.** The decision to escalate to a planner is made by code (`decidir_escalado`), with auditable rules:
  - the driver won't cooperate or gives no ETA;
  - breakdown, accident or reefer problem;
  - refrigerated load with any incident;
  - delay over 60 minutes.
- **Turn limit.** If the call doesn't close in 8 turns, it's logged as failed and escalated.

```mermaid
flowchart LR
    L[Load in transit] --> C[Voice call<br/>Claude + Web Speech API]
    C --> X[Structured record<br/>location, ETA, incident]
    X --> R{decidir_escalado<br/>rules in code}
    R -->|ok| D[Dashboard]
    R -->|breakdown, reefer issue,<br/>delay > 60 min, no ETA| P[Escalate to planner]
```

## Evaluation

Another model plays the driver, following a script with a hidden situation: flat tyre, temperature out of range, wrong number, a driver who won't talk, Galician mixed with Spanish, etc. The agent only hears what the driver says. Then what it recorded is compared with the script's ground truth.

| Result (14 Dec 2026, claude-opus-5-5, effort low) | |
|---|---|
| Calls fully correct | 20 / 20 |
| ETA (±15 min) | 20 / 20 |
| Incident type | 20 / 20 |
| Correct escalation | 20 / 20 |
| Agent turns per call | 3.2 |

The first run scored 19/20. The bug was in my test case: the rule escalates any incident on a refrigerated load and the agent did that correctly. I fixed the case, not the agent.

## Run it

```bash
ant auth login                       # or export ANTHROPIC_API_KEY
uv run pytest -q                     # 7 offline tests
uv run python -m evals.simulacion    # 20 calls against simulated drivers
uv run uvicorn app:app --port 8766
```
