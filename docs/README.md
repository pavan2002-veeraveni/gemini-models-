# Gemini Assessment Lab — Documentation

Complete technical documentation for **Topic 15 — Implement Gemini Models in Code** (FastAPI + `google-genai` SDK + React/Vite/TypeScript + Docker + GitHub Actions CI/CD).

## Contents

| Document | Scope |
|---|---|
| [PROJECT_DOCUMENTATION.md](./PROJECT_DOCUMENTATION.md) | **Single complete assessor-grade project document** (overview, requirements map, design, architecture, API, function calling, guardrails, testing, results, ~300-word reflection, submission checklist) |
| [01-codebase-overview.md](./01-codebase-overview.md) | Repository layout, module responsibilities, dependencies, environment variables, and REST API catalog |
| [02-system-design.md](./02-system-design.md) | Architecture diagrams, execution sequences, database schema, guardrail design, container & CI/CD topology |
| [03-implementation-details.md](./03-implementation-details.md) | Deep walkthrough of the 5 Gemini tasks, shared execution engine, CLI, frontend, and QA defects resolved |
| [04-execution-and-deployment.md](./04-execution-and-deployment.md) | Local dev setup, CLI commands, Docker build/run, GitHub Actions CI/CD pipeline, and troubleshooting |
| [05-test-plan-and-results.md](./05-test-plan-and-results.md) | Test strategy, full 42-test matrix, recorded execution results, Docker smoke checks, secret scan, and Topic 15 rubric scorecard |
| [06-guardrail-evidence.md](./06-guardrail-evidence.md) | Verbatim trace evidence for all 6 required guardrails, safety block handling, and secret scan |
| [gemini-assessment-context-and-master-prompt.md](./gemini-assessment-context-and-master-prompt.md) | Original assessment specification and architectural context |

## Quick Facts

- **Backend**: Python 3.10+ (Docker `3.12-slim`, local venv `3.13.15`), FastAPI, Uvicorn, Pydantic v2, `google-genai`, SQLite
- **Frontend**: React 18.3, TypeScript 5.7, Vite 6.4, `lucide-react`
- **Container**: Single multi-stage [Dockerfile](../Dockerfile) serving both API and built SPA on port `8000` as non-root `appuser` (`uid=10001`)
- **CI/CD**: Single GitHub Actions workflow [.github/workflows/ci-cd.yml](../.github/workflows/ci-cd.yml) (secret scan → backend pytest → frontend build → Docker build & smoke test → GHCR publish on `main`)
- **Automated Verification**: `42 passed, 0 failed` (`pytest backend/tests -v`), clean `tsc -b && vite build`, verified Docker build (`322MB` initial / cached rebuild) and live container smoke tests, plus green 5/5 GitHub Actions CI/CD pipeline
