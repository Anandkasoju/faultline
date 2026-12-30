-- Two schemas keep the future out of the past.
--   raw   everything we have loaded. Only the loader and the scorer read it.
--   asof  views that show only what was public on `faultline.as_of`.
-- Detectors (and later, agents) run as faultline_reader, which cannot read raw.

CREATE SCHEMA IF NOT EXISTS raw;
CREATE SCHEMA IF NOT EXISTS asof;

CREATE TABLE IF NOT EXISTS raw.complaints (
    odi_number       text NOT NULL,
    make             text NOT NULL,
    model            text NOT NULL,
    model_year       int  NOT NULL,          -- 9999 means unknown
    component        text NOT NULL,          -- normalized system, used for matching
    component_detail text NOT NULL,          -- as published
    received_date    date NOT NULL,
    known_from       date NOT NULL,          -- first day the public could have seen it
    crash            boolean NOT NULL,
    fire             boolean NOT NULL,
    injured          int NOT NULL,
    deaths           int NOT NULL,
    narrative        text NOT NULL,
    cites_recall     boolean NOT NULL,       -- about an existing recall, not a new defect
    PRIMARY KEY (odi_number, make, model, model_year, component_detail)
);
CREATE INDEX IF NOT EXISTS complaints_known_from ON raw.complaints (known_from);
CREATE INDEX IF NOT EXISTS complaints_cluster ON raw.complaints (make, model, component, known_from);

CREATE TABLE IF NOT EXISTS raw.recalls (
    record_id        text PRIMARY KEY,
    campaign         text NOT NULL,
    make             text NOT NULL,
    model            text NOT NULL,
    model_year       int  NOT NULL,
    component        text NOT NULL,
    component_detail text NOT NULL,
    received_date    date NOT NULL,          -- the outcome date we score against
    known_from       date NOT NULL,
    affected         bigint,
    defect           text NOT NULL
);
CREATE INDEX IF NOT EXISTS recalls_received ON raw.recalls (received_date);
CREATE INDEX IF NOT EXISTS recalls_cluster ON raw.recalls (make, model, component);

CREATE TABLE IF NOT EXISTS raw.investigations (
    action_number    text NOT NULL,
    make             text NOT NULL,
    model            text NOT NULL,
    model_year       int  NOT NULL,
    component        text NOT NULL,
    component_detail text NOT NULL,
    opened_date      date NOT NULL,
    closed_date      date,
    campaign         text NOT NULL,          -- '' when none; one case can have several
    subject          text NOT NULL,
    summary          text NOT NULL,
    PRIMARY KEY (action_number, make, model, model_year, component_detail, campaign)
);

-- current_setting() raises an error when as_of was never set, so a forgotten
-- date fails loudly instead of quietly returning everything.
CREATE OR REPLACE VIEW asof.complaints AS
SELECT * FROM raw.complaints
WHERE known_from <= current_setting('faultline.as_of')::date;

CREATE OR REPLACE VIEW asof.recalls AS
SELECT * FROM raw.recalls
WHERE known_from <= current_setting('faultline.as_of')::date;

-- The published summary, subject and campaign are rewritten as a case develops, so they
-- stay hidden until the case has closed. DISTINCT matters: a case has one row per resulting
-- recall, so the row count alone would reveal how many recalls are coming.
CREATE OR REPLACE VIEW asof.investigations AS
SELECT DISTINCT action_number, make, model, model_year, component, component_detail, opened_date,
       CASE WHEN closed THEN closed_date END AS closed_date,
       CASE WHEN closed THEN nullif(campaign, '') END AS campaign,
       CASE WHEN closed THEN subject END AS subject,
       CASE WHEN closed THEN summary END AS summary
FROM (
    SELECT *, coalesce(closed_date <= current_setting('faultline.as_of')::date, false) AS closed
    FROM raw.investigations
    WHERE opened_date <= current_setting('faultline.as_of')::date
) i;

DO $$ BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'faultline_reader') THEN
        CREATE ROLE faultline_reader NOLOGIN;
    END IF;
END $$;
GRANT faultline_reader TO CURRENT_USER;
REVOKE ALL ON SCHEMA raw FROM PUBLIC, faultline_reader;
GRANT USAGE ON SCHEMA asof TO faultline_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA asof TO faultline_reader;
