-- YouTube Book Agent — job tracking schema (SQLite)
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    input_type TEXT NOT NULL CHECK (input_type IN ('pdf', 'title')),
    pdf_path TEXT,
    title TEXT,
    status TEXT NOT NULL,
    current_stage TEXT,
    error_message TEXT,
    workspace_dir TEXT NOT NULL,
    artifacts_json TEXT NOT NULL DEFAULT '{}',
    options_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS job_stages (
    job_id TEXT NOT NULL,
    stage TEXT NOT NULL,
    status TEXT NOT NULL,
    artifact_path TEXT,
    error_message TEXT,
    started_at TEXT,
    finished_at TEXT,
    PRIMARY KEY (job_id, stage),
    FOREIGN KEY (job_id) REFERENCES jobs (id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_jobs_updated_at ON jobs (updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_job_stages_job_id ON job_stages (job_id);
