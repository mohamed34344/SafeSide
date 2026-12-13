-- =====================================================================
-- 001 — Original cancer_db schema, ported 1:1 from SQLite to PostgreSQL
-- Tables, columns, keys and views are kept exactly as in the original
-- file (database/original/sqlite_original_schema.sql). Only the type
-- spelling changes (INT -> integer). Do NOT edit; extend in 002+.
-- =====================================================================

CREATE TABLE IF NOT EXISTS cancer_types(
  id      integer PRIMARY KEY,
  name_en text,
  name_ar text
);

CREATE TABLE IF NOT EXISTS sources(
  id     integer PRIMARY KEY,
  pmc_id text,
  title  text,
  url    text
);

CREATE TABLE IF NOT EXISTS cases(
  id integer PRIMARY KEY,
  cancer_type_id integer,
  source_id integer,
  case_label text,
  age integer,
  sex text,
  nationality text,
  notes text,
  asymptomatic_at_presentation integer,
  method text
);

CREATE TABLE IF NOT EXISTS symptoms(
  id integer PRIMARY KEY,
  name text UNIQUE
);

CREATE TABLE IF NOT EXISTS case_symptoms(
  case_id integer,
  symptom_id integer,
  evidence text,
  PRIMARY KEY(case_id, symptom_id)
);

CREATE TABLE IF NOT EXISTS risk_factors(
  id integer PRIMARY KEY,
  name text UNIQUE,
  kind text
);

CREATE TABLE IF NOT EXISTS case_risk_factors(
  case_id integer,
  risk_factor_id integer,
  present integer,
  evidence text,
  PRIMARY KEY(case_id, risk_factor_id)
);

CREATE TABLE IF NOT EXISTS source_symptoms(
  id integer PRIMARY KEY,
  cancer_type_id integer,
  symptom text,
  source_url text,
  note text,
  source_note text,
  UNIQUE(cancer_type_id, symptom)
);

CREATE TABLE IF NOT EXISTS source_habits(
  id integer PRIMARY KEY,
  cancer_type_id integer,
  habit text,
  kind text,
  source_url text,
  note text,
  UNIQUE(cancer_type_id, habit)
);

CREATE TABLE IF NOT EXISTS settings(
  key text PRIMARY KEY,
  value text,
  note text
);

CREATE TABLE IF NOT EXISTS readme(
  topic text,
  text text
);

-- ---------------- original views (same SQL, PostgreSQL dialect) ----------------
CREATE OR REPLACE VIEW symptom_counts AS
 SELECT t.name_en AS cancer_type, s.name AS symptom, COUNT(DISTINCT cs.case_id) AS n_cases
 FROM case_symptoms cs JOIN cases ca ON ca.id = cs.case_id
 JOIN cancer_types t ON t.id = ca.cancer_type_id
 JOIN symptoms s ON s.id = cs.symptom_id
 GROUP BY t.id, s.id;

CREATE OR REPLACE VIEW risk_factor_counts AS
 SELECT t.name_en AS cancer_type, r.name AS risk_factor, r.kind, COUNT(DISTINCT cr.case_id) AS n_cases
 FROM case_risk_factors cr JOIN cases ca ON ca.id = cr.case_id
 JOIN cancer_types t ON t.id = ca.cancer_type_id
 JOIN risk_factors r ON r.id = cr.risk_factor_id
 WHERE cr.present = 1
 GROUP BY t.id, r.id;

CREATE OR REPLACE VIEW qualified_symptoms AS
 SELECT * FROM symptom_counts
 WHERE n_cases > (SELECT CAST(value AS integer) FROM settings WHERE key = 'min_cases');

CREATE OR REPLACE VIEW final_symptoms AS
 SELECT t.name_en AS cancer_type, t.name_ar AS cancer_type_ar, s.symptom AS symptom,
        'source link'::text AS origin, s.source_url AS detail
   FROM source_symptoms s JOIN cancer_types t ON t.id = s.cancer_type_id
 UNION ALL
 SELECT q.cancer_type, t.name_ar, q.symptom, 'clinical cases'::text, q.n_cases || ' cases'
   FROM qualified_symptoms q JOIN cancer_types t ON t.name_en = q.cancer_type;

CREATE OR REPLACE VIEW final_habits AS
 SELECT t.name_en AS cancer_type, t.name_ar AS cancer_type_ar, h.habit AS habit, h.kind AS kind,
        'source link'::text AS origin, h.source_url AS detail
   FROM source_habits h JOIN cancer_types t ON t.id = h.cancer_type_id
 UNION ALL
 SELECT r.cancer_type, t.name_ar, r.risk_factor, r.kind, 'clinical cases'::text, r.n_cases || ' cases'
   FROM risk_factor_counts r JOIN cancer_types t ON t.name_en = r.cancer_type
  WHERE r.kind = 'habit';

CREATE OR REPLACE VIEW type_overview AS
 SELECT t.id, t.name_en, t.name_ar,
  (SELECT COUNT(*) FROM cases c WHERE c.cancer_type_id = t.id) AS n_cases,
  (SELECT COUNT(*) FROM final_symptoms f WHERE f.cancer_type = t.name_en) AS n_symptoms,
  (SELECT COUNT(*) FROM final_habits h WHERE h.cancer_type = t.name_en) AS n_habits
 FROM cancer_types t;
