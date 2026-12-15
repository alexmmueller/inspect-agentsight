-- Exact audit_events table from pinned upstream sqlite.rs (synthetic tests only).
CREATE TABLE IF NOT EXISTS audit_events (
  id TEXT PRIMARY KEY,
  timestamp_ms INTEGER NOT NULL,
  audit_type TEXT NOT NULL,
  pid INTEGER,
  comm TEXT,
  subject TEXT,
  action TEXT,
  target TEXT,
  status TEXT,
  summary TEXT,
  details_json TEXT NOT NULL DEFAULT '{}',
  view_source TEXT NOT NULL DEFAULT 'unknown',
  confidence REAL
);
