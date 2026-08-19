-- SDK Usage Intelligence schema.
-- One table per pipeline stage, so "which stage produced this row" is never ambiguous.
-- Portable across SQLite and PostgreSQL/Supabase: TEXT/INTEGER/REAL only, JSON in TEXT.

-- ---------------------------------------------------------------- runs / observability
CREATE TABLE IF NOT EXISTS runs (
  run_id        TEXT PRIMARY KEY,
  package       TEXT NOT NULL,
  registry      TEXT NOT NULL,
  language      TEXT NOT NULL,
  created_at    TEXT NOT NULL,
  config_json   TEXT
);

-- Every stage execution lands here: what ran, how long, how many rows, did it fail.
CREATE TABLE IF NOT EXISTS stage_runs (
  run_id        TEXT NOT NULL,
  stage         TEXT NOT NULL,
  started_at    TEXT NOT NULL,
  finished_at   TEXT,
  status        TEXT NOT NULL,          -- running | ok | failed
  counts_json   TEXT,                   -- {"in": n, "out": n, "skipped": n, ...}
  error         TEXT,
  PRIMARY KEY (run_id, stage, started_at)
);

-- Per-item problems. One query answers "what went wrong and where".
CREATE TABLE IF NOT EXISTS issues (
  run_id        TEXT NOT NULL,
  stage         TEXT NOT NULL,
  subject       TEXT NOT NULL,          -- repo full_name, file path, version...
  kind          TEXT NOT NULL,          -- clone_failed | parse_error | no_manifest | ...
  detail        TEXT,
  created_at    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_issues_run ON issues (run_id, stage, kind);

-- ---------------------------------------------------------------- stage 1: discovery
CREATE TABLE IF NOT EXISTS repos (
  repo_id            TEXT PRIMARY KEY,   -- host/owner/name
  host               TEXT NOT NULL,
  owner              TEXT NOT NULL,
  name               TEXT NOT NULL,
  discovered_via     TEXT NOT NULL,      -- dependents_page | ecosystems | explicit_list | org
  stars              INTEGER,
  is_fork            INTEGER,
  is_archived        INTEGER,
  -- filled by stage 2 (retrieval)
  clone_status       TEXT,               -- pending | cloned | failed | skipped_too_big
  snapshot_sha       TEXT,
  snapshot_at        TEXT,
  uses_sdk           INTEGER,            -- genuine-use confirmation (import found), not just declared
  vendors_sdk        INTEGER,            -- repo contains a vendored copy of the SDK itself
  -- filled by stage 3b (dimensions); derived from the clone, not from an API
  created_at         TEXT,
  pushed_at          TEXT,
  contributor_count  INTEGER,
  commits_last_year  INTEGER,
  commits_total      INTEGER,
  has_tests          INTEGER,
  has_ci             INTEGER,
  has_container      INTEGER,
  is_library         INTEGER,
  seriousness_tier   TEXT,               -- T0 experiment | T1 hobby | T2 active | T3 production
  owner_type         TEXT,               -- org | user | unknown
  company            TEXT,
  company_source     TEXT,
  frameworks_json    TEXT,
  runtime_style      TEXT,               -- sync | async | mixed | unknown
  co_deps_json       TEXT,               -- unlabeled co-installed packages
  sdk_version_spec   TEXT,
  sdk_version        TEXT,               -- resolved
  version_resolution TEXT,               -- exact | range | indeterminate
  version_source     TEXT,               -- lockfile | manifest | vendored | unknown
  releases_behind    INTEGER,
  version_age_days   INTEGER,
  sdk_first_seen_at  TEXT,
  sdk_last_touched_at TEXT,
  sdk_days_present   INTEGER,
  sdk_churn_commits  INTEGER,
  sdk_maintained     INTEGER,
  agent_artifacts_json TEXT,
  dupe_of            TEXT,
  license            TEXT,
  corpus             TEXT NOT NULL DEFAULT 'wild'  -- wild | official_examples
);

-- ---------------------------------------------------------------- stage 2/3: files
CREATE TABLE IF NOT EXISTS files (
  repo_id        TEXT NOT NULL,
  path           TEXT NOT NULL,
  blob_sha       TEXT,
  path_class     TEXT NOT NULL,         -- executed | test | example | notebook | script | docs | unknown
  sdk_touching   INTEGER NOT NULL,
  parse_ok       INTEGER,
  parse_error    TEXT,
  first_commit_at TEXT,
  last_commit_at  TEXT,
  PRIMARY KEY (repo_id, path)
);

-- ---------------------------------------------------------------- stage 3: usage records
CREATE TABLE IF NOT EXISTS usage_records (
  record_id           TEXT PRIMARY KEY,
  repo_id             TEXT NOT NULL,
  snapshot_sha        TEXT,
  file_path           TEXT NOT NULL,
  language            TEXT NOT NULL,
  adapter_version     TEXT NOT NULL,
  schema_version      TEXT NOT NULL,
  path_class          TEXT NOT NULL,
  symbol              TEXT,              -- usage-style public path, NULL when receiver unknown
  symbol_kind         TEXT,
  receiver_chain      TEXT,
  receiver_resolution TEXT NOT NULL,
  resolution_confidence TEXT NOT NULL,   -- certain | inferred | unknown
  line                INTEGER,
  end_line            INTEGER,
  args_json           TEXT,
  context_json        TEXT,              -- abstract, language-neutral context features
  language_detail_json TEXT,             -- raw syntax detail; rules may NOT read this
  sdk_version         TEXT,
  version_resolution  TEXT,
  introduced_at       TEXT,              -- blame: when this line first appeared
  last_modified_at    TEXT,
  commit_sha          TEXT,              -- blame commit for the call line
  authorship          TEXT,              -- marked_agent | likely_human | unknown
  authorship_tool     TEXT,
  in_catalog          INTEGER,           -- symbol exists in the SDK surface at this version
  stale               INTEGER            -- cannot execute on the resolved version
);
CREATE INDEX IF NOT EXISTS idx_usage_repo ON usage_records (repo_id);
CREATE INDEX IF NOT EXISTS idx_usage_symbol ON usage_records (symbol);

-- ---------------------------------------------------------------- stage 4: authorship
CREATE TABLE IF NOT EXISTS commits (
  repo_id        TEXT NOT NULL,
  commit_sha     TEXT NOT NULL,
  authored_at    TEXT,
  author_name    TEXT,
  author_email   TEXT,
  committer_name TEXT,
  label          TEXT NOT NULL,         -- marked_agent | likely_human | unknown
  tool           TEXT,
  evidence_json  TEXT,
  fingerprints_version TEXT,
  PRIMARY KEY (repo_id, commit_sha)
);

-- ---------------------------------------------------------------- surface catalog
CREATE TABLE IF NOT EXISTS releases (
  package      TEXT NOT NULL,
  version      TEXT NOT NULL,
  released_at  TEXT,
  yanked       INTEGER,
  ordinal      INTEGER,                 -- position in chronological release order
  surface_hash TEXT,
  PRIMARY KEY (package, version)
);

CREATE TABLE IF NOT EXISTS symbols (
  package        TEXT NOT NULL,
  public_path    TEXT NOT NULL,         -- usage-style path, e.g. clerk.Clerk.users.get
  canonical_path TEXT,                  -- definition site
  kind           TEXT,
  is_private     INTEGER,
  is_type_only   INTEGER,
  params_json    TEXT,
  introduced_in  TEXT,
  removed_in     TEXT,
  deprecated_in  TEXT,
  PRIMARY KEY (package, public_path)
);

CREATE TABLE IF NOT EXISTS catalog_honesty (
  package   TEXT NOT NULL,
  version   TEXT NOT NULL,
  note_kind TEXT NOT NULL,
  detail    TEXT
);

-- ---------------------------------------------------------------- stage 5/6: outputs
CREATE TABLE IF NOT EXISTS outliers (
  outlier_id     TEXT PRIMARY KEY,
  run_id         TEXT NOT NULL,
  detector       TEXT NOT NULL,
  description    TEXT NOT NULL,
  support_n      INTEGER NOT NULL,
  total_n        INTEGER,
  share          REAL,
  ci_low         REAL,
  ci_high        REAL,
  examples_json  TEXT,
  status         TEXT NOT NULL DEFAULT 'unreviewed',  -- unreviewed | fine | wrong | promoted
  promoted_rule  TEXT,
  labeled_by     TEXT,
  labeled_at     TEXT
);

CREATE TABLE IF NOT EXISTS findings (
  finding_id     TEXT PRIMARY KEY,
  run_id         TEXT NOT NULL,
  layer          TEXT NOT NULL,         -- A | B
  rule_id        TEXT,
  severity       TEXT NOT NULL,
  confidence     TEXT NOT NULL,
  title          TEXT NOT NULL,
  message        TEXT NOT NULL,
  owner_action   TEXT,
  evidence_json  TEXT,
  provenance_json TEXT,
  occurrences    INTEGER NOT NULL,
  repos_affected INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS finding_occurrences (
  finding_id  TEXT NOT NULL,
  record_id   TEXT NOT NULL,
  repo_id     TEXT NOT NULL,
  file_path   TEXT NOT NULL,
  line        INTEGER,
  sdk_version TEXT,
  authorship  TEXT,
  path_class  TEXT
);
CREATE INDEX IF NOT EXISTS idx_occ_finding ON finding_occurrences (finding_id);
