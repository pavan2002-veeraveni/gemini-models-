# 06 — Guardrail Verification Evidence

> **Transparency Note**: The trace excerpts below were generated directly by executing the real `app.core` and `app.tasks` production functions against an isolated temporary SQLite database with deterministic fake-client responses (no `GEMINI_API_KEY` required). Live Gemini API outputs are captured separately by running `.\backend\scripts\run_all_live.ps1` with your own `GEMINI_API_KEY`.

## Summary Matrix

| Guardrail | Required Evidence | Observed Result |
|---|---|---|
| **Step limit** | Log ending with the limit message | `step_limit_reached` at hop `2` (`limit: 2`) — `Function-call loop reached its 2-hop limit.` |
| **Timeout** | Log line showing the timeout firing | `timeout` with `duration_ms` — `Gemini request exceeded the configured timeout.` |
| **Retry** | Exponential backoff retry log excerpt | Attempt `1` (`503`) → `delay_ms: 250` → Attempt `2` (`503`) → `delay_ms: 500` → Attempt `3` succeeded |
| **Token budget** | Budget rejection log | `budget_rejected` (`estimated_tokens: 3001`, `max_chars: 12000`) before any model call |
| **Validation** | Quarantined failure example | `output_quarantined` (`error_type: "ValidationError"`) — invalid JSON never returned |
| **Safety handling** | Blocked response handled safely | `safety_blocked` (`provider_reason: "SAFETY"`) — graceful `status: "blocked"` |
| **Secret hygiene** | Repo scan proving no keys in source | `violations: 0 ([])` across `backend/` and `frontend/` |

## Verbatim Trace Excerpts

### 1. Step Limit (`step_limit_reached`)
```text
error: step_limit_reached | Function-call loop reached its 2-hop limit.
```
```json
[
  { "sequence": 1, "event_type": "model_call_started", "attempt": 1, "hop": null, "attributes": { "model": "gemini-2.5-flash", "timeout_ms": 20000 } },
  { "sequence": 2, "event_type": "model_call_completed", "attempt": 1, "hop": null, "attributes": { "duration_ms": 12, "usage": null } },
  { "sequence": 3, "event_type": "tool_executed", "attempt": null, "hop": 1, "attributes": { "tool": "word_count", "result": { "count": 2 } } },
  { "sequence": 4, "event_type": "model_call_started", "attempt": 1, "hop": null, "attributes": { "model": "gemini-2.5-flash", "timeout_ms": 20000 } },
  { "sequence": 5, "event_type": "model_call_completed", "attempt": 1, "hop": null, "attributes": { "duration_ms": 10, "usage": null } },
  { "sequence": 6, "event_type": "tool_executed", "attempt": null, "hop": 2, "attributes": { "tool": "word_count", "result": { "count": 2 } } },
  { "sequence": 7, "event_type": "step_limit_reached", "attempt": null, "hop": 2, "attributes": { "limit": 2 } }
]
```

### 2. Timeout (`timeout`)
```text
error: timeout | Gemini request exceeded the configured timeout.
```
```json
[
  { "sequence": 1, "event_type": "model_call_started", "attempt": 1, "hop": null, "attributes": { "model": "gemini-2.5-flash", "timeout_ms": 20000 } },
  { "sequence": 2, "event_type": "timeout", "attempt": 1, "hop": null, "attributes": { "duration_ms": 10 } }
]
```

### 3. Exponential Backoff Retry (`retry_scheduled` → recovery)
```json
[
  { "sequence": 1, "event_type": "model_call_started", "attempt": 1, "hop": null, "attributes": { "model": "gemini-2.5-flash", "timeout_ms": 20000 } },
  { "sequence": 2, "event_type": "model_call_failed", "attempt": 1, "hop": null, "attributes": { "transient": true, "error_type": "BusyErr", "status_code": 503 } },
  { "sequence": 3, "event_type": "retry_scheduled", "attempt": 1, "hop": null, "attributes": { "delay_ms": 250 } },
  { "sequence": 4, "event_type": "model_call_started", "attempt": 2, "hop": null, "attributes": { "model": "gemini-2.5-flash", "timeout_ms": 20000 } },
  { "sequence": 5, "event_type": "model_call_failed", "attempt": 2, "hop": null, "attributes": { "transient": true, "error_type": "BusyErr", "status_code": 503 } },
  { "sequence": 6, "event_type": "retry_scheduled", "attempt": 2, "hop": null, "attributes": { "delay_ms": 500 } },
  { "sequence": 7, "event_type": "model_call_started", "attempt": 3, "hop": null, "attributes": { "model": "gemini-2.5-flash", "timeout_ms": 20000 } },
  { "sequence": 8, "event_type": "model_call_completed", "attempt": 3, "hop": null, "attributes": { "duration_ms": 16, "usage": 10 } }
]
```
```text
recovered_result: {"text": "recovered", "model": "gemini-2.5-flash"}
```

### 4. Token Budget Rejection (`budget_rejected`)
```text
error: budget_rejected | Input exceeds the configured 12000-character budget.
```
```json
[
  { "sequence": 1, "event_type": "budget_rejected", "attempt": null, "hop": null, "attributes": { "estimated_tokens": 3001, "max_chars": 12000 } }
]
```

### 5. Validation Quarantine (`output_quarantined`)
```text
error: schema_invalid | Gemini output did not pass the required response schema.
```
```json
[
  { "sequence": 1, "event_type": "model_call_started", "attempt": 1, "hop": null, "attributes": { "model": "gemini-2.5-flash", "timeout_ms": 20000 } },
  { "sequence": 2, "event_type": "model_call_completed", "attempt": 1, "hop": null, "attributes": { "duration_ms": 11, "usage": null } },
  { "sequence": 3, "event_type": "output_quarantined", "attempt": null, "hop": null, "attributes": { "error_type": "ValidationError" } }
]
```

### 6. Safety Block Handling (`safety_blocked`)
```text
error: safety_blocked | Gemini blocked this response; the run completed safely.
```
```json
[
  { "sequence": 1, "event_type": "model_call_started", "attempt": 1, "hop": null, "attributes": { "model": "gemini-2.5-flash", "timeout_ms": 20000 } },
  { "sequence": 2, "event_type": "model_call_completed", "attempt": 1, "hop": null, "attributes": { "duration_ms": 9, "usage": null } },
  { "sequence": 3, "event_type": "safety_blocked", "attempt": null, "hop": null, "attributes": { "provider_reason": "SAFETY" } }
]
```

### 7. Secret Hygiene Scan
```text
=== SECRET_HYGIENE_SCAN ===
violations: 0 ([])
```

## Live Gemini API Evidence (Requires Your Key)

```powershell
$env:GEMINI_API_KEY = "<your-real-key>"
.\backend\scripts\run_all_live.ps1
```
