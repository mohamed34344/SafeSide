-- Original SQLite schema of cancer_db.sqlite, dumped verbatim (kept for reference; do not edit)
CREATE TABLE cancer_types(id INTEGER PRIMARY KEY, name_en TEXT, name_ar TEXT);

CREATE TABLE sources(id INTEGER PRIMARY KEY, pmc_id TEXT, title TEXT, url TEXT);

CREATE TABLE cases(id INTEGER PRIMARY KEY, cancer_type_id INT, source_id INT, case_label TEXT,
  age INT, sex TEXT, nationality TEXT, notes TEXT, asymptomatic_at_presentation INT, method TEXT);

CREATE TABLE symptoms(id INTEGER PRIMARY KEY, name TEXT UNIQUE);

CREATE TABLE case_symptoms(case_id INT, symptom_id INT, evidence TEXT, PRIMARY KEY(case_id,symptom_id));

CREATE TABLE risk_factors(id INTEGER PRIMARY KEY, name TEXT UNIQUE, kind TEXT);

CREATE TABLE case_risk_factors(case_id INT, risk_factor_id INT, present INT, evidence TEXT, PRIMARY KEY(case_id,risk_factor_id));

CREATE TABLE source_symptoms(id INTEGER PRIMARY KEY, cancer_type_id INT, symptom TEXT, source_url TEXT, note TEXT, source_note TEXT, UNIQUE(cancer_type_id,symptom));

CREATE TABLE source_habits(id INTEGER PRIMARY KEY, cancer_type_id INT, habit TEXT, kind TEXT, source_url TEXT, note TEXT, UNIQUE(cancer_type_id,habit));

CREATE TABLE settings(key TEXT PRIMARY KEY, value TEXT, note TEXT);

CREATE TABLE readme(topic TEXT, text TEXT);

CREATE VIEW symptom_counts AS
 SELECT t.name_en AS cancer_type, s.name AS symptom, COUNT(DISTINCT cs.case_id) AS n_cases
 FROM case_symptoms cs JOIN cases ca ON ca.id=cs.case_id JOIN cancer_types t ON t.id=ca.cancer_type_id
 JOIN symptoms s ON s.id=cs.symptom_id GROUP BY t.id,s.id;

CREATE VIEW risk_factor_counts AS
 SELECT t.name_en AS cancer_type, r.name AS risk_factor, r.kind, COUNT(DISTINCT cr.case_id) AS n_cases
 FROM case_risk_factors cr JOIN cases ca ON ca.id=cr.case_id JOIN cancer_types t ON t.id=ca.cancer_type_id
 JOIN risk_factors r ON r.id=cr.risk_factor_id WHERE cr.present=1 GROUP BY t.id,r.id;

CREATE VIEW qualified_symptoms AS SELECT * FROM symptom_counts WHERE n_cases > (SELECT CAST(value AS INT) FROM settings WHERE key='min_cases');

CREATE VIEW final_symptoms AS
 SELECT t.name_en AS cancer_type, t.name_ar AS cancer_type_ar, s.symptom AS symptom, 'source link' AS origin, s.source_url AS detail
   FROM source_symptoms s JOIN cancer_types t ON t.id=s.cancer_type_id
 UNION ALL
 SELECT q.cancer_type, t.name_ar, q.symptom, 'clinical cases', q.n_cases||' cases'
   FROM qualified_symptoms q JOIN cancer_types t ON t.name_en=q.cancer_type;

CREATE VIEW final_habits AS
 SELECT t.name_en AS cancer_type, t.name_ar AS cancer_type_ar, h.habit AS habit, h.kind AS kind, 'source link' AS origin, h.source_url AS detail
   FROM source_habits h JOIN cancer_types t ON t.id=h.cancer_type_id
 UNION ALL
 SELECT r.cancer_type, t.name_ar, r.risk_factor, r.kind, 'clinical cases', r.n_cases||' cases'
   FROM risk_factor_counts r JOIN cancer_types t ON t.name_en=r.cancer_type WHERE r.kind='habit';

CREATE VIEW type_overview AS
 SELECT t.id, t.name_en, t.name_ar,
  (SELECT COUNT(*) FROM cases c WHERE c.cancer_type_id=t.id) AS n_cases,
  (SELECT COUNT(*) FROM final_symptoms f WHERE f.cancer_type=t.name_en) AS n_symptoms,
  (SELECT COUNT(*) FROM final_habits h WHERE h.cancer_type=t.name_en) AS n_habits
 FROM cancer_types t;

