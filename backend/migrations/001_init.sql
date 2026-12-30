CREATE TABLE IF NOT EXISTS assessment_runs (
  id TEXT PRIMARY KEY, task_type TEXT NOT NULL, status TEXT NOT NULL,
  created_at TEXT NOT NULL, completed_at TEXT, model TEXT NOT NULL,
  input_summary TEXT NOT NULL, result_json TEXT, error_code TEXT,
  duration_ms INTEGER, usage_json TEXT
);
CREATE TABLE IF NOT EXISTS trace_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL,
  sequence INTEGER NOT NULL, timestamp TEXT NOT NULL, event_type TEXT NOT NULL,
  attempt INTEGER, hop INTEGER, attributes_json TEXT NOT NULL,
  FOREIGN KEY(run_id) REFERENCES assessment_runs(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_runs_created ON assessment_runs(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_trace_run_sequence ON trace_events(run_id, sequence);
