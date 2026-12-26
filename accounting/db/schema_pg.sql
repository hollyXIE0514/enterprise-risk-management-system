-- 套期会计智能体 · 核心数据模型 v1
-- 目标数据库：PostgreSQL 16，金额统一 NUMERIC(18,2)，日期用 ISO 文本。
-- 设计原则：关系表是主键，其余全部挂关系编号；版本、审批、日志从第一天就有。



-- 1. 主体
CREATE TABLE IF NOT EXISTS entity (
    id                  TEXT PRIMARY KEY,
    name                TEXT NOT NULL,
    parent_id           TEXT REFERENCES entity(id),
    functional_currency TEXT NOT NULL DEFAULT 'CNY',
    created_at          TEXT NOT NULL DEFAULT (to_char(now(), 'YYYY-MM-DD HH24:MI:SS'))
);

-- 1.1 用户
CREATE TABLE IF NOT EXISTS app_user (
    id            TEXT PRIMARY KEY,
    username      TEXT NOT NULL UNIQUE,
    name          TEXT NOT NULL,
    role          TEXT NOT NULL CHECK (role IN ('accountant','reviewer','admin','auditor')),
    password_hash TEXT NOT NULL,
    salt          TEXT NOT NULL,
    active        INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS user_entity (
    user_id   TEXT NOT NULL REFERENCES app_user(id) ON DELETE CASCADE,
    entity_id TEXT NOT NULL REFERENCES entity(id),
    PRIMARY KEY (user_id, entity_id)
);

-- 1.2 会话
CREATE TABLE IF NOT EXISTS session (
    token      TEXT PRIMARY KEY,
    user_id    TEXT NOT NULL REFERENCES app_user(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);

-- 2. 敞口
CREATE TABLE IF NOT EXISTS exposure (
    id            TEXT PRIMARY KEY,
    entity_id     TEXT NOT NULL REFERENCES entity(id),
    ref           TEXT NOT NULL,
    description   TEXT NOT NULL,
    kind          TEXT NOT NULL CHECK (kind IN ('asset','liability','firm_commitment','forecast','net_investment')),
    risk          TEXT NOT NULL CHECK (risk IN ('fx','interest_rate','commodity','credit')),
    currency      TEXT NOT NULL,
    notional      NUMERIC(18,2) NOT NULL CHECK (notional > 0),
    maturity      TEXT NOT NULL,
    is_probable  INTEGER NOT NULL DEFAULT 1,
    hedged_pct    NUMERIC(6,4) NOT NULL DEFAULT 0,
    status        TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','partial','hedged','closed')),
    display_json  TEXT,
    counterparty_entity_id TEXT REFERENCES entity(id),
    created_at    TEXT NOT NULL DEFAULT (to_char(now(), 'YYYY-MM-DD HH24:MI:SS'))
);

-- 3. 套期工具
CREATE TABLE IF NOT EXISTS instrument (
    id                TEXT PRIMARY KEY,
    ref               TEXT NOT NULL UNIQUE,
    kind              TEXT NOT NULL CHECK (kind IN ('forward','option','swap','futures','non_derivative')),
    notional          NUMERIC(18,2) NOT NULL CHECK (notional > 0),
    currency          TEXT NOT NULL,
    start_date        TEXT NOT NULL,
    end_date          TEXT NOT NULL,
    counterparty      TEXT NOT NULL,
    credit_rating     TEXT NOT NULL DEFAULT 'AA',
    is_derivative     INTEGER NOT NULL DEFAULT 1,
    is_written_option INTEGER NOT NULL DEFAULT 0,
    description       TEXT,
    created_at        TEXT NOT NULL DEFAULT (to_char(now(), 'YYYY-MM-DD HH24:MI:SS')),
    CHECK (end_date > start_date)
);

-- 4. 套期关系（核心）
CREATE TABLE IF NOT EXISTS hedge_relation (
    id            TEXT PRIMARY KEY,
    name          TEXT NOT NULL,
    entity_id     TEXT NOT NULL REFERENCES entity(id),
    type          TEXT NOT NULL CHECK (type IN ('fair_value','cash_flow','net_investment')),
    status        TEXT NOT NULL DEFAULT 'draft'
                  CHECK (status IN ('draft','pending','active','rebalancing','terminated','archived')),
    exposure_id   TEXT REFERENCES exposure(id),
    instrument_id TEXT NOT NULL REFERENCES instrument(id),
    ratio         NUMERIC(10,4) NOT NULL CHECK (ratio > 0),
    designated_on TEXT NOT NULL,
    method        TEXT NOT NULL,
    risk          TEXT,
    pair          TEXT,
    objective     TEXT,
    strategy      TEXT,
    ineffective_reason TEXT,
    ratio_basis   TEXT,
    payload_json  TEXT,
    display_json  TEXT,
    doc_complete  INTEGER NOT NULL DEFAULT 0,
    doc_status    TEXT NOT NULL DEFAULT 'draft' CHECK (doc_status IN ('draft','pending','reviewed')),
    version       INTEGER NOT NULL DEFAULT 1,
    rule_pack     TEXT NOT NULL DEFAULT 'CAS24-2017',
    created_at    TEXT NOT NULL DEFAULT (to_char(now(), 'YYYY-MM-DD HH24:MI:SS')),
    updated_at    TEXT NOT NULL DEFAULT (to_char(now(), 'YYYY-MM-DD HH24:MI:SS'))
);

-- 5. 估值快照（每期一条，保留曲线版本）
CREATE TABLE IF NOT EXISTS valuation (
    id               TEXT PRIMARY KEY,
    relation_id      TEXT NOT NULL REFERENCES hedge_relation(id),
    as_of            TEXT NOT NULL,
    instrument_fv    NUMERIC(18,2) NOT NULL,
    hedged_pv        NUMERIC(18,2) NOT NULL,
    spot_component   NUMERIC(18,2),
    model            TEXT NOT NULL DEFAULT 'forward_dcf',
    curve_version    TEXT,
    assumptions_json TEXT,
    source           TEXT NOT NULL DEFAULT '系统快照',
    is_primary       INTEGER NOT NULL DEFAULT 1,
    created_at       TEXT NOT NULL DEFAULT (to_char(now(), 'YYYY-MM-DD HH24:MI:SS')),
    UNIQUE (relation_id, as_of, source)
);

-- 6. 有效性测试
CREATE TABLE IF NOT EXISTS effectiveness_test (
    id           TEXT PRIMARY KEY,
    relation_id  TEXT NOT NULL REFERENCES hedge_relation(id),
    test_date    TEXT NOT NULL,
    method       TEXT NOT NULL,
    economic_ok  INTEGER NOT NULL,
    credit_ok    INTEGER NOT NULL,
    ratio_ok     INTEGER NOT NULL,
    offset_ratio NUMERIC(10,4),
    r2           NUMERIC(8,4),
    ineffective  NUMERIC(18,2) NOT NULL DEFAULT 0,
    conclusion   TEXT NOT NULL CHECK (conclusion IN ('effective','rebalance','terminate')),
    label        TEXT,
    notes        TEXT,
    tested_by    TEXT,
    reviewed_by  TEXT,
    created_at   TEXT NOT NULL DEFAULT (to_char(now(), 'YYYY-MM-DD HH24:MI:SS'))
);

-- 7. 凭证
CREATE TABLE IF NOT EXISTS journal_entry (
    id          TEXT PRIMARY KEY,
    relation_id TEXT NOT NULL REFERENCES hedge_relation(id),
    period      TEXT NOT NULL,
    entry_date  TEXT NOT NULL,
    no          TEXT NOT NULL,
    entry_type  TEXT NOT NULL DEFAULT 'period',
    summary     TEXT NOT NULL,
    status      TEXT NOT NULL DEFAULT 'draft'
                CHECK (status IN ('draft','reviewed','posted','superseded','reversed')),
    version     INTEGER NOT NULL DEFAULT 1,
    source_json TEXT,
    created_at  TEXT NOT NULL DEFAULT (to_char(now(), 'YYYY-MM-DD HH24:MI:SS')),
    UNIQUE (relation_id, period, entry_type, no, version)
);

-- 8. 分录行
CREATE TABLE IF NOT EXISTS journal_line (
    id           TEXT PRIMARY KEY,
    entry_id     TEXT NOT NULL REFERENCES journal_entry(id) ON DELETE CASCADE,
    line_no      INTEGER NOT NULL,
    account_code TEXT,
    account_name TEXT NOT NULL,
    debit        NUMERIC(18,2) NOT NULL DEFAULT 0 CHECK (debit >= 0),
    credit       NUMERIC(18,2) NOT NULL DEFAULT 0 CHECK (credit >= 0),
    CHECK (NOT (debit > 0 AND credit > 0)),
    UNIQUE (entry_id, line_no)
);

-- 8.1 摊销计划（公允价值套期的账面调整）
CREATE TABLE IF NOT EXISTS amortization_schedule (
    id                 TEXT PRIMARY KEY,
    relation_id        TEXT NOT NULL REFERENCES hedge_relation(id),
    period             TEXT NOT NULL,
    seq                INTEGER NOT NULL,
    opening_cents      INTEGER NOT NULL DEFAULT 0,
    interest_cents     INTEGER NOT NULL DEFAULT 0,
    amortization_cents INTEGER NOT NULL DEFAULT 0,
    closing_cents      INTEGER NOT NULL DEFAULT 0,
    booked             INTEGER NOT NULL DEFAULT 0,
    UNIQUE (relation_id, period)
);

-- 9. 储备台账（OCI 滚动）
CREATE TABLE IF NOT EXISTS hedge_cost_ledger (
    id                 TEXT PRIMARY KEY,
    relation_id        TEXT NOT NULL REFERENCES hedge_relation(id),
    period             TEXT NOT NULL,
    opening_cents      INTEGER NOT NULL DEFAULT 0,
    additions_cents    INTEGER NOT NULL DEFAULT 0,
    reclassified_cents INTEGER NOT NULL DEFAULT 0,
    closing_cents      INTEGER NOT NULL DEFAULT 0,
    created_at         TEXT NOT NULL DEFAULT (to_char(now(), 'YYYY-MM-DD HH24:MI:SS')),
    UNIQUE (relation_id, period),
    CHECK (closing_cents = opening_cents + additions_cents - reclassified_cents)
);

CREATE TABLE IF NOT EXISTS reserve_ledger (
    id                 TEXT PRIMARY KEY,
    relation_id        TEXT NOT NULL REFERENCES hedge_relation(id),
    period             TEXT NOT NULL,
    opening_cents      INTEGER NOT NULL DEFAULT 0,
    additions_cents    INTEGER NOT NULL DEFAULT 0,
    reclassified_cents INTEGER NOT NULL DEFAULT 0,
    closing_cents      INTEGER NOT NULL DEFAULT 0,
    created_at         TEXT NOT NULL DEFAULT (to_char(now(), 'YYYY-MM-DD HH24:MI:SS')),
    UNIQUE (relation_id, period),
    CHECK (closing_cents = opening_cents + additions_cents - reclassified_cents)
);

-- 10. 披露数据点
CREATE TABLE IF NOT EXISTS disclosure_item (
    id          TEXT PRIMARY KEY,
    period      TEXT NOT NULL,
    code        TEXT NOT NULL,
    label       TEXT NOT NULL,
    standard    TEXT,
    value_text  TEXT,
    value_num   NUMERIC(18,2),
    source      TEXT,
    checked     INTEGER NOT NULL DEFAULT 0,
    UNIQUE (period, code)
);

-- 11. 审批
CREATE TABLE IF NOT EXISTS approval (
    id          TEXT PRIMARY KEY,
    object_type TEXT NOT NULL,
    object_id   TEXT NOT NULL,
    step        INTEGER NOT NULL,
    approver    TEXT NOT NULL,
    decision    TEXT NOT NULL CHECK (decision IN ('approved','rejected')),
    comment     TEXT,
    version     INTEGER NOT NULL DEFAULT 1,
    decided_at  TEXT NOT NULL DEFAULT (to_char(now(), 'YYYY-MM-DD HH24:MI:SS'))
);

-- 12.0.1 审计包哈希存证
CREATE TABLE IF NOT EXISTS audit_package_registry (
    id            TEXT PRIMARY KEY,
    package_hash  TEXT NOT NULL,
    package_type  TEXT NOT NULL,
    scope         TEXT,
    period        TEXT,
    relation_id   TEXT,
    filename      TEXT,
    created_by    TEXT NOT NULL,
    created_at    TEXT NOT NULL DEFAULT (to_char(now(), 'YYYY-MM-DD HH24:MI:SS'))
);
CREATE INDEX IF NOT EXISTS idx_package_registry_hash ON audit_package_registry(package_hash);

-- 12.0.2 审计包归档（导入恢复）
CREATE TABLE IF NOT EXISTS audit_archive (
    id            TEXT PRIMARY KEY,
    package_hash  TEXT NOT NULL UNIQUE,
    package_type  TEXT NOT NULL,
    scope         TEXT,
    period        TEXT,
    relation_id   TEXT,
    filename      TEXT,
    package_json  TEXT NOT NULL,
    manifest_json TEXT,
    imported_by   TEXT NOT NULL,
    imported_at   TEXT NOT NULL DEFAULT (to_char(now(), 'YYYY-MM-DD HH24:MI:SS'))
);

-- 12.0.3 合并报表版本留痕
CREATE TABLE IF NOT EXISTS consolidation_report_version (
    id            TEXT PRIMARY KEY,
    period        TEXT NOT NULL,
    version       INTEGER NOT NULL,
    generated_by  TEXT NOT NULL,
    generated_at  TEXT NOT NULL,
    snapshot_hash TEXT NOT NULL,
    snapshot_json TEXT NOT NULL,
    note          TEXT,
    UNIQUE (period, version)
);

-- 12.0.4 情景预警处理记录
CREATE TABLE IF NOT EXISTS scenario_alert_state (
    id          TEXT PRIMARY KEY,
    period      TEXT NOT NULL,
    alert_id    TEXT NOT NULL,
    status      TEXT NOT NULL CHECK (status IN ('ack','ignored')),
    note        TEXT,
    acted_by    TEXT NOT NULL,
    acted_at    TEXT NOT NULL DEFAULT (to_char(now(), 'YYYY-MM-DD HH24:MI:SS')),
    UNIQUE (period, alert_id)
);

-- 12.0.5 审计包恢复记录
CREATE TABLE IF NOT EXISTS audit_restore_record (
    id            TEXT PRIMARY KEY,
    archive_id    TEXT,
    package_hash  TEXT,
    period        TEXT,
    created_by    TEXT NOT NULL,
    created_at    TEXT NOT NULL DEFAULT (to_char(now(), 'YYYY-MM-DD HH24:MI:SS')),
    relations     INTEGER NOT NULL DEFAULT 0,
    tests         INTEGER NOT NULL DEFAULT 0,
    entries       INTEGER NOT NULL DEFAULT 0,
    journal_lines INTEGER NOT NULL DEFAULT 0,
    reserve_rows  INTEGER NOT NULL DEFAULT 0,
    attachments   INTEGER NOT NULL DEFAULT 0,
    approvals     INTEGER NOT NULL DEFAULT 0,
    note          TEXT
);

-- 12. 审计日志
CREATE TABLE IF NOT EXISTS audit_log (
    id          TEXT PRIMARY KEY,
    actor       TEXT NOT NULL,
    action      TEXT NOT NULL,
    object_type TEXT NOT NULL,
    object_id   TEXT NOT NULL,
    detail      TEXT,
    prev_hash   TEXT,
    hash        TEXT,
    before_json TEXT,
    after_json  TEXT,
    ip          TEXT,
    created_at  TEXT NOT NULL DEFAULT (to_char(now(), 'YYYY-MM-DD HH24:MI:SS'))
);

-- 12.1 市场数据（每个键保留最新一条）
CREATE TABLE IF NOT EXISTS market_data (
    kind  TEXT NOT NULL CHECK (kind IN ('fx_spot','fx_forward','commodity','rates')),
    key   TEXT NOT NULL,
    value      NUMERIC(18,6) NOT NULL,
    as_of      TEXT NOT NULL,
    source     TEXT,
    fetched_at TEXT,
    PRIMARY KEY (kind, key)
);

-- 12.2 期末关账
CREATE TABLE IF NOT EXISTS period_close (
    period    TEXT PRIMARY KEY,
    status    TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','closed')),
    closed_by TEXT,
    closed_at TEXT,
    note      TEXT
);

-- 12.2.1 合并抵销台账
CREATE TABLE IF NOT EXISTS consolidation_elimination (
    id             TEXT PRIMARY KEY,
    period         TEXT NOT NULL,
    from_entity_id TEXT NOT NULL REFERENCES entity(id),
    to_entity_id   TEXT NOT NULL REFERENCES entity(id),
    effect         TEXT NOT NULL CHECK (effect IN ('reserve','exposure','none')),
    amount         NUMERIC(18,2) NOT NULL CHECK (amount > 0),
    currency       TEXT NOT NULL DEFAULT 'CNY',
    reference      TEXT,
    note           TEXT,
    created_by     TEXT NOT NULL,
    created_at     TEXT NOT NULL DEFAULT (to_char(now(), 'YYYY-MM-DD HH24:MI:SS'))
);
CREATE INDEX IF NOT EXISTS idx_elimination_period ON consolidation_elimination(period);

-- 12.3 总账余额（按期间导入）
CREATE TABLE IF NOT EXISTS gl_balance (
    id             TEXT PRIMARY KEY,
    period         TEXT NOT NULL,
    account_code   TEXT,
    account_name   TEXT NOT NULL,
    opening_cents  INTEGER NOT NULL DEFAULT 0,
    debit_cents    INTEGER NOT NULL DEFAULT 0,
    credit_cents   INTEGER NOT NULL DEFAULT 0,
    closing_cents  INTEGER NOT NULL DEFAULT 0,
    imported_at    TEXT NOT NULL DEFAULT (to_char(now(), 'YYYY-MM-DD HH24:MI:SS')),
    UNIQUE (period, account_code, account_name)
);

-- 12.4 任务执行记录
CREATE TABLE IF NOT EXISTS task_run (
    id           TEXT PRIMARY KEY,
    task         TEXT NOT NULL,
    period       TEXT NOT NULL,
    mode         TEXT NOT NULL CHECK (mode IN ('dry_run','run')),
    status       TEXT NOT NULL,
    summary_json TEXT NOT NULL,
    created_at   TEXT NOT NULL DEFAULT (to_char(now(), 'YYYY-MM-DD HH24:MI:SS'))
);

-- 12.5 上游数据包链接
CREATE TABLE IF NOT EXISTS bundle_link (
    relation_id           TEXT PRIMARY KEY REFERENCES hedge_relation(id),
    task_id               TEXT NOT NULL,
    company_id            TEXT NOT NULL,
    generation_id         TEXT NOT NULL,
    case_bundle_id        TEXT NOT NULL,
    derivatives_bundle_id TEXT NOT NULL,
    report_bundle_id      TEXT,
    rule_pack             TEXT NOT NULL DEFAULT 'CAS24-2017',
    gaps_json             TEXT,
    imported_at           TEXT NOT NULL DEFAULT (to_char(now(), 'YYYY-MM-DD HH24:MI:SS'))
);

-- 12.3 上游原始包存档
CREATE TABLE IF NOT EXISTS upstream_bundle (
    id             TEXT PRIMARY KEY,
    task_id        TEXT NOT NULL,
    generation_id  TEXT NOT NULL,
    producer_node  TEXT NOT NULL,
    bundle_type    TEXT NOT NULL CHECK (bundle_type IN ('case','derivatives','report')),
    bundle_id      TEXT NOT NULL UNIQUE,
    payload_json   TEXT NOT NULL,
    payload_hash   TEXT NOT NULL,
    imported_at    TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP),
    status         TEXT NOT NULL DEFAULT 'imported' CHECK (status IN ('imported','rejected','superseded')),
    error          TEXT
);
CREATE INDEX IF NOT EXISTS idx_upstream_task ON upstream_bundle(task_id, generation_id);

-- 13. 预警
CREATE TABLE IF NOT EXISTS alert (
    id          TEXT PRIMARY KEY,
    level       TEXT NOT NULL CHECK (level IN ('red','amber','blue')),
    relation_id TEXT REFERENCES hedge_relation(id),
    title       TEXT NOT NULL,
    description TEXT NOT NULL,
    meta        TEXT,
    action      TEXT,
    status      TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','closed')),
    created_at  TEXT NOT NULL DEFAULT (to_char(now(), 'YYYY-MM-DD HH24:MI:SS'))
);

-- 14. 应用元数据（报告期、趋势序列等）
CREATE TABLE IF NOT EXISTS app_meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_relation_status ON hedge_relation(status);
CREATE INDEX IF NOT EXISTS idx_relation_entity ON hedge_relation(entity_id);
CREATE INDEX IF NOT EXISTS idx_valuation_relation ON valuation(relation_id, as_of);
CREATE INDEX IF NOT EXISTS idx_entry_period ON journal_entry(period);
CREATE INDEX IF NOT EXISTS idx_entry_relation ON journal_entry(relation_id);
CREATE INDEX IF NOT EXISTS idx_audit_object ON audit_log(object_type, object_id);


-- 18.1 导入批次
CREATE TABLE IF NOT EXISTS import_batch (
    id          TEXT PRIMARY KEY,
    kind        TEXT NOT NULL,
    created_by  TEXT NOT NULL,
    created_at  TEXT NOT NULL DEFAULT (to_char(now(), 'YYYY-MM-DD HH24:MI:SS')),
    status      TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','rolled_back')),
    summary_json TEXT,
    undo_json   TEXT
);

-- 18.2 附件
CREATE TABLE IF NOT EXISTS attachment (
    id           TEXT PRIMARY KEY,
    object_type  TEXT NOT NULL,
    object_id    TEXT NOT NULL,
    filename     TEXT NOT NULL,
    category     TEXT NOT NULL DEFAULT 'other',
    version      INTEGER NOT NULL DEFAULT 1,
    is_final     INTEGER NOT NULL DEFAULT 0,
    content_type TEXT NOT NULL,
    size         INTEGER NOT NULL,
    sha256       TEXT NOT NULL,
    uploaded_by  TEXT NOT NULL,
    created_at   TEXT NOT NULL DEFAULT (to_char(now(), 'YYYY-MM-DD HH24:MI:SS')),
    data         BYTEA NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_attachment_object ON attachment(object_type, object_id);


-- 18.3 总账过账批次
CREATE TABLE IF NOT EXISTS gl_posting_batch (
    id            TEXT PRIMARY KEY,
    period        TEXT NOT NULL,
    entry_ids_json TEXT NOT NULL,
    csv_text      TEXT NOT NULL,
    status        TEXT NOT NULL DEFAULT 'exported' CHECK (status IN ('exported','posted','failed')),
    response      TEXT,
    created_by    TEXT NOT NULL,
    created_at    TEXT NOT NULL DEFAULT (to_char(now(), 'YYYY-MM-DD HH24:MI:SS'))
);
