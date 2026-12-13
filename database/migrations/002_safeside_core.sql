-- =====================================================================
-- 002 — SafeSide core tables. Everything here is ADDED next to the
-- original tables; nothing in 001 is altered except new FK constraints
-- (the importer verifies there are no orphan rows before this runs).
-- =====================================================================

CREATE EXTENSION IF NOT EXISTS citext;
CREATE EXTENSION IF NOT EXISTS pg_trgm;

-- ---------- referential integrity for the original relations ----------
DO $$ BEGIN
  ALTER TABLE cases ADD CONSTRAINT fk_cases_type   FOREIGN KEY (cancer_type_id) REFERENCES cancer_types(id);
  ALTER TABLE cases ADD CONSTRAINT fk_cases_source FOREIGN KEY (source_id) REFERENCES sources(id);
  ALTER TABLE case_symptoms ADD CONSTRAINT fk_cs_case FOREIGN KEY (case_id) REFERENCES cases(id) ON DELETE CASCADE;
  ALTER TABLE case_symptoms ADD CONSTRAINT fk_cs_symptom FOREIGN KEY (symptom_id) REFERENCES symptoms(id);
  ALTER TABLE case_risk_factors ADD CONSTRAINT fk_crf_case FOREIGN KEY (case_id) REFERENCES cases(id) ON DELETE CASCADE;
  ALTER TABLE case_risk_factors ADD CONSTRAINT fk_crf_rf FOREIGN KEY (risk_factor_id) REFERENCES risk_factors(id);
  ALTER TABLE source_symptoms ADD CONSTRAINT fk_ss_type FOREIGN KEY (cancer_type_id) REFERENCES cancer_types(id);
  ALTER TABLE source_habits ADD CONSTRAINT fk_sh_type FOREIGN KEY (cancer_type_id) REFERENCES cancer_types(id);
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

CREATE INDEX IF NOT EXISTS ix_cases_type ON cases(cancer_type_id);
CREATE INDEX IF NOT EXISTS ix_cs_symptom ON case_symptoms(symptom_id);
CREATE INDEX IF NOT EXISTS ix_crf_rf ON case_risk_factors(risk_factor_id);

-- New ids for rows added after import must not collide with imported ids.
CREATE SEQUENCE IF NOT EXISTS cancer_types_id_seq OWNED BY cancer_types.id;
ALTER TABLE cancer_types ALTER COLUMN id SET DEFAULT nextval('cancer_types_id_seq');
CREATE SEQUENCE IF NOT EXISTS symptoms_id_seq OWNED BY symptoms.id;
ALTER TABLE symptoms ALTER COLUMN id SET DEFAULT nextval('symptoms_id_seq');
CREATE SEQUENCE IF NOT EXISTS sources_id_seq OWNED BY sources.id;
ALTER TABLE sources ALTER COLUMN id SET DEFAULT nextval('sources_id_seq');
CREATE SEQUENCE IF NOT EXISTS source_symptoms_id_seq OWNED BY source_symptoms.id;
ALTER TABLE source_symptoms ALTER COLUMN id SET DEFAULT nextval('source_symptoms_id_seq');
CREATE SEQUENCE IF NOT EXISTS source_habits_id_seq OWNED BY source_habits.id;
ALTER TABLE source_habits ALTER COLUMN id SET DEFAULT nextval('source_habits_id_seq');

-- ---------- metadata added to cancer types (1:1, keeps original table intact) ----------
CREATE TABLE IF NOT EXISTS cancer_type_meta(
  cancer_type_id integer PRIMARY KEY REFERENCES cancer_types(id) ON DELETE CASCADE,
  slug text UNIQUE NOT NULL,
  anatomy_required text[] NOT NULL DEFAULT '{}',   -- e.g. {prostate}; empty = anyone
  specialty_ar text,
  is_blood_cancer boolean NOT NULL DEFAULT false,
  origin text NOT NULL DEFAULT 'original_db'          -- original_db | safeside_seed | admin
);

-- ---------- Arabic labels for original rows (translations, not new facts) ----------
CREATE TABLE IF NOT EXISTS translations(
  entity text NOT NULL,          -- symptoms | source_symptoms | source_habits | risk_factors
  entity_id integer NOT NULL,
  text_ar text NOT NULL,
  PRIMARY KEY(entity, entity_id)
);

-- ---------- symptom concepts used by the assessment engine ----------
-- A concept groups the original rows that describe the same complaint:
-- db_symptom_ids -> symptoms.id (case reports), source_symptom_ids -> source_symptoms.id
CREATE TABLE IF NOT EXISTS symptom_concepts(
  code text PRIMARY KEY,
  name_ar text NOT NULL,
  group_code text NOT NULL,
  specificity text NOT NULL CHECK (specificity IN ('specific','nonspecific')),
  episodic boolean NOT NULL DEFAULT false,
  anatomy_required text,
  modules text[] NOT NULL DEFAULT '{}',
  db_symptom_ids integer[] NOT NULL DEFAULT '{}',
  source_symptom_ids integer[] NOT NULL DEFAULT '{}',
  synonyms text[] NOT NULL DEFAULT '{}',
  desc_ar text, other_causes_ar text, when_eval_ar text,
  specialty_ar text, tests_ar text, self_care_ar text,
  active boolean NOT NULL DEFAULT true,
  review_status text NOT NULL DEFAULT 'Pending' CHECK (review_status IN ('Pending','Reviewed','Verified','Rejected')),
  reviewer_id bigint, approved_at timestamptz
);

-- ---------- users / roles ----------
CREATE TABLE IF NOT EXISTS users(
  id bigserial PRIMARY KEY,
  email citext UNIQUE NOT NULL,
  password_hash text NOT NULL,
  role text NOT NULL DEFAULT 'user' CHECK (role IN ('user','doctor','admin')),
  display_name text,
  age integer CHECK (age IS NULL OR age BETWEEN 13 AND 120),
  sex text CHECK (sex IS NULL OR sex IN ('male','female')),
  guardian_consent boolean NOT NULL DEFAULT false,
  medical_license text,            -- doctors only
  is_active boolean NOT NULL DEFAULT true,
  created_at timestamptz NOT NULL DEFAULT now(),
  last_login_at timestamptz
);

CREATE TABLE IF NOT EXISTS auth_sessions(
  token_hash text PRIMARY KEY,
  user_id bigint NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  created_at timestamptz NOT NULL DEFAULT now(),
  expires_at timestamptz NOT NULL,
  ip text, user_agent text
);
CREATE INDEX IF NOT EXISTS ix_auth_sessions_user ON auth_sessions(user_id);

-- Temporary, consent-free visitor session. Purged automatically at expires_at.
CREATE TABLE IF NOT EXISTS visitor_sessions(
  id uuid PRIMARY KEY,
  token_hash text UNIQUE NOT NULL,
  email citext,                     -- held only for this session, deleted with it
  age integer NOT NULL CHECK (age BETWEEN 13 AND 120),
  sex text NOT NULL CHECK (sex IN ('male','female')),
  anatomy jsonb NOT NULL DEFAULT '{}'::jsonb,
  guardian_consent boolean NOT NULL DEFAULT false,
  user_id bigint REFERENCES users(id) ON DELETE SET NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  expires_at timestamptz NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_visitor_expires ON visitor_sessions(expires_at);

CREATE TABLE IF NOT EXISTS assessments(
  id uuid PRIMARY KEY,
  visitor_session_id uuid REFERENCES visitor_sessions(id) ON DELETE CASCADE,
  user_id bigint REFERENCES users(id) ON DELETE CASCADE,
  status text NOT NULL DEFAULT 'in_progress' CHECK (status IN ('in_progress','completed')),
  state jsonb NOT NULL DEFAULT '{}'::jsonb,
  result jsonb,
  persisted boolean NOT NULL DEFAULT false,         -- true only after explicit consent
  shared_with_doctors boolean NOT NULL DEFAULT false,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  completed_at timestamptz,
  CHECK (persisted = false OR user_id IS NOT NULL),
  CHECK (shared_with_doctors = false OR persisted = true)
);
CREATE INDEX IF NOT EXISTS ix_assess_user ON assessments(user_id);
CREATE INDEX IF NOT EXISTS ix_assess_shared ON assessments(shared_with_doctors) WHERE shared_with_doctors;

CREATE TABLE IF NOT EXISTS consents(
  id bigserial PRIMARY KEY,
  user_id bigint REFERENCES users(id) ON DELETE CASCADE,
  visitor_session_id uuid REFERENCES visitor_sessions(id) ON DELETE SET NULL,
  kind text NOT NULL CHECK (kind IN ('session_processing','guardian','save_data','share_with_doctors','marketing_email')),
  granted boolean NOT NULL,
  text_version text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);

-- ---------- Evidence-Based Medical Knowledge Engine ----------
CREATE TABLE IF NOT EXISTS evidence_records(
  id bigserial PRIMARY KEY,
  kind text NOT NULL CHECK (kind IN ('symptom_link','risk_factor_link','guideline_rule','red_flag','case_report_aggregate','library_section','agent_finding')),
  text_en text,
  text_ar text,
  cancer_type_id integer REFERENCES cancer_types(id),
  concept_code text,                -- symptom concept used by the engine
  evidence_type text NOT NULL,      -- clinical_guideline | official_health_org | case_reports | ai_agent_web | expert_review
  source_name text NOT NULL,
  source_url text,
  published_date date,
  source_reliability text NOT NULL CHECK (source_reliability IN ('high','medium','low')),
  review_status text NOT NULL DEFAULT 'Pending' CHECK (review_status IN ('Pending','Reviewed','Verified','Rejected')),
  reviewer_id bigint REFERENCES users(id),
  reviewer_name text,
  approved_at timestamptz,
  rule jsonb,                        -- machine-readable rule for guideline_rule / red_flag
  origin_table text,
  origin_id integer,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CHECK (review_status <> 'Verified' OR (reviewer_id IS NOT NULL AND approved_at IS NOT NULL))
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_evidence_origin ON evidence_records(origin_table, origin_id, kind) WHERE origin_table IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_evidence_status ON evidence_records(review_status);
CREATE INDEX IF NOT EXISTS ix_evidence_concept ON evidence_records(concept_code);
CREATE INDEX IF NOT EXISTS ix_evidence_text_trgm ON evidence_records USING gin ((coalesce(text_ar,'') || ' ' || coalesce(text_en,'')) gin_trgm_ops);

CREATE TABLE IF NOT EXISTS evidence_reviews(
  id bigserial PRIMARY KEY,
  evidence_id bigint NOT NULL REFERENCES evidence_records(id) ON DELETE CASCADE,
  reviewer_id bigint NOT NULL REFERENCES users(id),
  from_status text NOT NULL,
  to_status text NOT NULL,
  note text,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS doctor_notes(
  id bigserial PRIMARY KEY,
  doctor_id bigint NOT NULL REFERENCES users(id),
  evidence_id bigint REFERENCES evidence_records(id) ON DELETE CASCADE,
  assessment_id uuid REFERENCES assessments(id) ON DELETE CASCADE,
  note text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  CHECK (evidence_id IS NOT NULL OR assessment_id IS NOT NULL)
);

-- ---------- Egypt care directory ----------
CREATE TABLE IF NOT EXISTS facilities(
  id bigserial PRIMARY KEY,
  name_ar text NOT NULL,
  name_en text,
  kind text NOT NULL,               -- government | university | charity | national_program | emergency
  services text[] NOT NULL DEFAULT '{}',  -- screening | diagnostics | oncology | consultation | emergency
  audience_ar text,
  governorate text,
  address_ar text,
  phone text,
  website text,
  source_url text NOT NULL,
  last_checked date NOT NULL,
  review_status text NOT NULL DEFAULT 'Pending' CHECK (review_status IN ('Pending','Reviewed','Verified','Rejected')),
  notes_ar text
);

-- ---------- AI agent findings (always Pending until a doctor reviews) ----------
CREATE TABLE IF NOT EXISTS agent_findings(
  id bigserial PRIMARY KEY,
  query text NOT NULL,
  answer_ar text NOT NULL,
  sources jsonb NOT NULL DEFAULT '[]'::jsonb,
  model text,
  latency_ms integer,
  review_status text NOT NULL DEFAULT 'Pending' CHECK (review_status IN ('Pending','Reviewed','Verified','Rejected')),
  promoted_evidence_id bigint REFERENCES evidence_records(id),
  created_at timestamptz NOT NULL DEFAULT now()
);

-- ---------- audit + anonymous usage stats ----------
CREATE TABLE IF NOT EXISTS audit_log(
  id bigserial PRIMARY KEY,
  actor_id bigint REFERENCES users(id),
  actor_role text,
  action text NOT NULL,
  entity text NOT NULL,
  entity_id text,
  before jsonb,
  after jsonb,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_audit_created ON audit_log(created_at DESC);

CREATE TABLE IF NOT EXISTS usage_events(
  id bigserial PRIMARY KEY,
  kind text NOT NULL,               -- session_started | assessment_completed | path_A..D | assistant_query | library_view
  detail text,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_usage_kind ON usage_events(kind, created_at);

CREATE TABLE IF NOT EXISTS contact_messages(
  id bigserial PRIMARY KEY,
  name text, email citext, message text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS schema_migrations(
  version text PRIMARY KEY,
  applied_at timestamptz NOT NULL DEFAULT now()
);

CREATE UNIQUE INDEX IF NOT EXISTS ux_evidence_ruleid ON evidence_records(kind, (rule->>'id')) WHERE rule ? 'id';
