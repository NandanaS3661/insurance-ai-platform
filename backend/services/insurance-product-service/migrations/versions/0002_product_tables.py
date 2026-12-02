"""Product tables, quote numbering and the published-version immutability trigger (SDD §3.7, verbatim DDL).

Revision ID: 0002
Revises: 0001
"""

from alembic import op

from insurance_shared.common.technical_tables import run_sql_script

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

UPGRADE_SQL = r"""
CREATE TABLE products (
  id                 UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  code               TEXT NOT NULL,
  name               TEXT NOT NULL,
  line               TEXT NOT NULL,
  short_description  TEXT NOT NULL,
  status             TEXT NOT NULL DEFAULT 'DRAFT',
  current_version_id UUID NULL,               -- the PUBLISHED version (FK added below)
  status_reason      TEXT NULL,
  is_synthetic       BOOLEAN NOT NULL DEFAULT true,
  created_by         UUID NOT NULL,           -- Identity users.id (no FK: other service)
  version            INTEGER NOT NULL DEFAULT 1,
  created_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
  deleted_at         TIMESTAMPTZ NULL,
  CONSTRAINT ck_products_code   CHECK (code ~ '^[A-Z0-9][A-Z0-9-]{2,29}$'),
  CONSTRAINT ck_products_name   CHECK (char_length(name) BETWEEN 3 AND 120),
  CONSTRAINT ck_products_line   CHECK (line IN ('HEALTH','LIFE','MOTOR','HOME')),
  CONSTRAINT ck_products_desc   CHECK (char_length(short_description) BETWEEN 10 AND 500),
  CONSTRAINT ck_products_status CHECK (status IN ('DRAFT','ACTIVE','INACTIVE')),
  CONSTRAINT ck_products_active_has_version CHECK (status <> 'ACTIVE' OR current_version_id IS NOT NULL)
);
CREATE UNIQUE INDEX uq_products_code ON products (code) WHERE deleted_at IS NULL;
CREATE INDEX ix_products_line_status ON products (line, status) WHERE deleted_at IS NULL;
CREATE INDEX ix_products_name ON products (lower(name));
CREATE TRIGGER trg_products_updated BEFORE UPDATE ON products FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TABLE product_versions (
  id                   UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  product_id           UUID NOT NULL REFERENCES products(id),
  version_no           INTEGER NOT NULL,
  status               TEXT NOT NULL DEFAULT 'DRAFT',
  currency             CHAR(3) NOT NULL DEFAULT 'INR',
  term_months          INTEGER NULL,          -- required to publish [PENDING D-08 values]
  renewal_window_days  INTEGER NULL,          -- NULL = renewal not offered [PENDING D-08]
  quote_validity_days  INTEGER NOT NULL DEFAULT 30,  -- technical default [PENDING D-28]
  description          TEXT NULL,
  terms_text           TEXT NULL,             -- plain-language terms summary [PENDING business content]
  rating_factors       JSONB NOT NULL DEFAULT '[]'::jsonb,
  effective_from       DATE NULL,
  based_on_version_id  UUID NULL REFERENCES product_versions(id),
  published_at         TIMESTAMPTZ NULL,
  published_by         UUID NULL,
  retired_at           TIMESTAMPTZ NULL,
  created_by           UUID NOT NULL,
  version              INTEGER NOT NULL DEFAULT 1,
  created_at           TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at           TIMESTAMPTZ NOT NULL DEFAULT now(),
  CONSTRAINT uq_pv_product_version_no UNIQUE (product_id, version_no),
  CONSTRAINT ck_pv_version_no   CHECK (version_no >= 1),
  CONSTRAINT ck_pv_status       CHECK (status IN ('DRAFT','PUBLISHED','RETIRED')),
  CONSTRAINT ck_pv_currency     CHECK (currency ~ '^[A-Z]{3}$'),
  CONSTRAINT ck_pv_term         CHECK (term_months IS NULL OR term_months BETWEEN 1 AND 600),
  CONSTRAINT ck_pv_renewal      CHECK (renewal_window_days IS NULL OR renewal_window_days BETWEEN 0 AND 365),
  CONSTRAINT ck_pv_quote_valid  CHECK (quote_validity_days BETWEEN 1 AND 365),
  CONSTRAINT ck_pv_factors      CHECK (jsonb_typeof(rating_factors) = 'array'),
  CONSTRAINT ck_pv_published    CHECK (status = 'DRAFT' OR (term_months IS NOT NULL AND published_at IS NOT NULL AND published_by IS NOT NULL)),
  CONSTRAINT ck_pv_retired      CHECK (status <> 'RETIRED' OR retired_at IS NOT NULL)
);
CREATE UNIQUE INDEX uq_pv_one_published ON product_versions (product_id) WHERE status = 'PUBLISHED';
CREATE UNIQUE INDEX uq_pv_one_draft     ON product_versions (product_id) WHERE status = 'DRAFT';
CREATE TRIGGER trg_pv_updated BEFORE UPDATE ON product_versions FOR EACH ROW EXECUTE FUNCTION set_updated_at();
ALTER TABLE products ADD CONSTRAINT fk_products_current_version
  FOREIGN KEY (current_version_id) REFERENCES product_versions(id);

CREATE TABLE coverages (
  id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  product_version_id  UUID NOT NULL REFERENCES product_versions(id) ON DELETE CASCADE,
  code                TEXT NOT NULL,
  name                TEXT NOT NULL,
  description         TEXT NOT NULL,
  is_mandatory        BOOLEAN NOT NULL DEFAULT false,
  sum_insured_min     NUMERIC(14,2) NOT NULL,
  sum_insured_max     NUMERIC(14,2) NOT NULL,
  sum_insured_step    NUMERIC(14,2) NOT NULL,
  deductible_amount   NUMERIC(14,2) NULL,     -- [PENDING business values]
  waiting_period_days INTEGER NULL,           -- [PENDING business values]
  exclusions_text     TEXT NULL,
  display_order       INTEGER NOT NULL DEFAULT 0,
  created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
  CONSTRAINT uq_coverages_code UNIQUE (product_version_id, code),
  CONSTRAINT ck_cov_code   CHECK (code ~ '^[A-Z0-9_]{2,40}$'),
  CONSTRAINT ck_cov_name   CHECK (char_length(name) BETWEEN 3 AND 120),
  CONSTRAINT ck_cov_si     CHECK (sum_insured_min > 0 AND sum_insured_max >= sum_insured_min AND sum_insured_step > 0),
  CONSTRAINT ck_cov_ded    CHECK (deductible_amount IS NULL OR deductible_amount >= 0),
  CONSTRAINT ck_cov_wait   CHECK (waiting_period_days IS NULL OR waiting_period_days >= 0)
);
CREATE INDEX ix_coverages_version ON coverages (product_version_id, display_order);
CREATE TRIGGER trg_cov_updated BEFORE UPDATE ON coverages FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TABLE premium_rules (
  id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  product_version_id  UUID NOT NULL REFERENCES product_versions(id) ON DELETE CASCADE,
  coverage_id         UUID NULL REFERENCES coverages(id) ON DELETE CASCADE,
  rule_type           TEXT NOT NULL,
  priority            INTEGER NOT NULL DEFAULT 100,
  factor_key          TEXT NULL,
  operator            TEXT NULL,
  comparison_value    JSONB NULL,
  adjustment_method   TEXT NULL,
  amount              NUMERIC(18,8) NOT NULL,
  description         TEXT NOT NULL,
  created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
  CONSTRAINT ck_pr_type     CHECK (rule_type IN ('BASE_RATE','FIXED_BASE','ADJUSTMENT','MINIMUM_PREMIUM','TAX_PERCENT')),
  CONSTRAINT ck_pr_operator CHECK (operator IS NULL OR operator IN ('EQ','NEQ','GT','GTE','LT','LTE','BETWEEN','IN','NOT_IN')),
  CONSTRAINT ck_pr_method   CHECK (adjustment_method IS NULL OR adjustment_method IN ('MULTIPLY','ADD')),
  CONSTRAINT ck_pr_shape CHECK (
       (rule_type IN ('BASE_RATE','FIXED_BASE') AND coverage_id IS NOT NULL AND factor_key IS NULL
          AND operator IS NULL AND adjustment_method IS NULL)
    OR (rule_type = 'ADJUSTMENT' AND factor_key IS NOT NULL AND operator IS NOT NULL
          AND comparison_value IS NOT NULL AND adjustment_method IS NOT NULL)
    OR (rule_type IN ('MINIMUM_PREMIUM','TAX_PERCENT') AND coverage_id IS NULL AND factor_key IS NULL
          AND operator IS NULL AND adjustment_method IS NULL)),
  CONSTRAINT ck_pr_amount CHECK ((rule_type = 'ADJUSTMENT' AND adjustment_method = 'ADD') OR amount >= 0),
  CONSTRAINT ck_pr_multiply CHECK (NOT (rule_type = 'ADJUSTMENT' AND adjustment_method = 'MULTIPLY' AND amount <= 0)),
  CONSTRAINT ck_pr_tax CHECK (rule_type <> 'TAX_PERCENT' OR amount <= 1),
  CONSTRAINT ck_pr_desc CHECK (char_length(description) BETWEEN 3 AND 300)
);
CREATE UNIQUE INDEX uq_pr_one_base_per_coverage ON premium_rules (coverage_id) WHERE rule_type IN ('BASE_RATE','FIXED_BASE');
CREATE UNIQUE INDEX uq_pr_one_minimum ON premium_rules (product_version_id) WHERE rule_type = 'MINIMUM_PREMIUM';
CREATE INDEX ix_pr_version ON premium_rules (product_version_id, priority);
CREATE TRIGGER trg_pr_updated BEFORE UPDATE ON premium_rules FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TABLE eligibility_rules (
  id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  product_version_id  UUID NOT NULL REFERENCES product_versions(id) ON DELETE CASCADE,
  factor_key          TEXT NOT NULL,
  operator            TEXT NOT NULL,
  comparison_value    JSONB NOT NULL,
  failure_code        TEXT NOT NULL,
  failure_message     TEXT NOT NULL,
  priority            INTEGER NOT NULL DEFAULT 100,
  created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
  CONSTRAINT ck_er_operator CHECK (operator IN ('EQ','NEQ','GT','GTE','LT','LTE','BETWEEN','IN','NOT_IN','EXISTS')),
  CONSTRAINT ck_er_code     CHECK (failure_code ~ '^[A-Z0-9_]{3,60}$'),
  CONSTRAINT ck_er_message  CHECK (char_length(failure_message) BETWEEN 5 AND 300)
);
CREATE INDEX ix_er_version ON eligibility_rules (product_version_id, priority);
CREATE TRIGGER trg_er_updated BEFORE UPDATE ON eligibility_rules FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TABLE product_required_documents (
  id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  product_version_id  UUID NOT NULL REFERENCES product_versions(id) ON DELETE CASCADE,
  document_type       TEXT NOT NULL,
  is_mandatory        BOOLEAN NOT NULL DEFAULT true,
  description         TEXT NOT NULL,
  max_files           INTEGER NOT NULL DEFAULT 1,
  created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
  CONSTRAINT uq_prd_type UNIQUE (product_version_id, document_type),
  CONSTRAINT ck_prd_type CHECK (document_type IN ('IDENTITY_PROOF','ADDRESS_PROOF','AGE_PROOF','INCOME_PROOF',
      'MEDICAL_REPORT','VEHICLE_REGISTRATION','PROPERTY_PROOF','PHOTOGRAPH','OTHER')),
  CONSTRAINT ck_prd_max  CHECK (max_files BETWEEN 1 AND 10),
  CONSTRAINT ck_prd_desc CHECK (char_length(description) BETWEEN 3 AND 300)
);
CREATE TRIGGER trg_prd_updated BEFORE UPDATE ON product_required_documents FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE SEQUENCE quote_number_seq;
CREATE TABLE quotes (
  id                       UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  quote_number             TEXT NOT NULL DEFAULT ('Q-' || to_char(now() AT TIME ZONE 'UTC','YYYY') || '-'
                                                  || lpad(nextval('quote_number_seq')::text, 7, '0')),
  product_id               UUID NOT NULL REFERENCES products(id),
  product_version_id       UUID NOT NULL REFERENCES product_versions(id),
  purpose                  TEXT NOT NULL,
  client_id                UUID NULL,             -- Identity users.id of the insured client, if known
  requested_by             UUID NOT NULL,         -- user id, or the admin on whose behalf a service acted
  requested_by_role        TEXT NOT NULL,
  input_factors            JSONB NOT NULL,
  selected_coverages       JSONB NOT NULL,
  premium_breakdown        JSONB NOT NULL,
  total_premium            NUMERIC(14,2) NOT NULL,
  currency                 CHAR(3) NOT NULL,
  status                   TEXT NOT NULL DEFAULT 'ISSUED',
  valid_until              TIMESTAMPTZ NOT NULL,
  accepted_reference_type  TEXT NULL,
  accepted_reference_id    UUID NULL,
  accepted_at              TIMESTAMPTZ NULL,
  created_at               TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at               TIMESTAMPTZ NOT NULL DEFAULT now(),
  CONSTRAINT uq_quotes_number UNIQUE (quote_number),
  CONSTRAINT ck_q_purpose  CHECK (purpose IN ('ESTIMATE','APPLICATION','RENEWAL')),
  CONSTRAINT ck_q_role     CHECK (requested_by_role IN ('CLIENT','AGENT','ADMIN','SERVICE')),
  CONSTRAINT ck_q_status   CHECK (status IN ('ISSUED','ACCEPTED')),
  CONSTRAINT ck_q_total    CHECK (total_premium >= 0),
  CONSTRAINT ck_q_currency CHECK (currency ~ '^[A-Z]{3}$'),
  CONSTRAINT ck_q_valid    CHECK (valid_until > created_at),
  CONSTRAINT ck_q_cov      CHECK (jsonb_typeof(selected_coverages) = 'array' AND jsonb_array_length(selected_coverages) > 0),
  CONSTRAINT ck_q_ref_type CHECK (accepted_reference_type IS NULL OR accepted_reference_type IN ('APPLICATION','RENEWAL_REQUEST')),
  CONSTRAINT ck_q_accepted CHECK ((status = 'ACCEPTED') =
      (accepted_at IS NOT NULL AND accepted_reference_id IS NOT NULL AND accepted_reference_type IS NOT NULL)),
  CONSTRAINT ck_q_client_purpose CHECK (purpose = 'ESTIMATE' OR client_id IS NOT NULL)
);
CREATE INDEX ix_quotes_client    ON quotes (client_id, created_at DESC) WHERE client_id IS NOT NULL;
CREATE INDEX ix_quotes_requester ON quotes (requested_by, created_at DESC);
CREATE INDEX ix_quotes_product   ON quotes (product_id, created_at DESC);
CREATE INDEX ix_quotes_valid     ON quotes (valid_until) WHERE status = 'ISSUED';
CREATE TRIGGER trg_quotes_updated BEFORE UPDATE ON quotes FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE OR REPLACE FUNCTION forbid_change_to_published_version() RETURNS trigger AS $$
DECLARE v_status TEXT;
BEGIN
  SELECT status INTO v_status FROM product_versions
   WHERE id = COALESCE(NEW.product_version_id, OLD.product_version_id);
  IF v_status IS DISTINCT FROM 'DRAFT' THEN
    RAISE EXCEPTION 'product version % is % and cannot be modified',
      COALESCE(NEW.product_version_id, OLD.product_version_id), v_status USING ERRCODE = 'check_violation';
  END IF;
  RETURN COALESCE(NEW, OLD);
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_cov_immutable BEFORE INSERT OR UPDATE OR DELETE ON coverages
  FOR EACH ROW EXECUTE FUNCTION forbid_change_to_published_version();
CREATE TRIGGER trg_pr_immutable  BEFORE INSERT OR UPDATE OR DELETE ON premium_rules
  FOR EACH ROW EXECUTE FUNCTION forbid_change_to_published_version();
CREATE TRIGGER trg_er_immutable  BEFORE INSERT OR UPDATE OR DELETE ON eligibility_rules
  FOR EACH ROW EXECUTE FUNCTION forbid_change_to_published_version();
CREATE TRIGGER trg_prd_immutable BEFORE INSERT OR UPDATE OR DELETE ON product_required_documents
  FOR EACH ROW EXECUTE FUNCTION forbid_change_to_published_version();
"""

DOWNGRADE_SQL = """
DROP TABLE IF EXISTS quotes;
DROP SEQUENCE IF EXISTS quote_number_seq;
DROP TABLE IF EXISTS product_required_documents;
DROP TABLE IF EXISTS eligibility_rules;
DROP TABLE IF EXISTS premium_rules;
DROP TABLE IF EXISTS coverages;
ALTER TABLE IF EXISTS products DROP CONSTRAINT IF EXISTS fk_products_current_version;
DROP TABLE IF EXISTS product_versions;
DROP TABLE IF EXISTS products;
DROP FUNCTION IF EXISTS forbid_change_to_published_version();
"""


def upgrade() -> None:
    run_sql_script(op.get_bind(), UPGRADE_SQL)


def downgrade() -> None:
    run_sql_script(op.get_bind(), DOWNGRADE_SQL)
