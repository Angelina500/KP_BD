-- Владелец и search_path задаются в tools/manage.py.
CREATE TABLE customers (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    full_name varchar(150) NOT NULL CHECK (length(trim(full_name)) >= 2),
    phone varchar(20) NOT NULL UNIQUE CHECK (phone ~ '^[+][0-9]{10,15}$'),
    email varchar(254) CHECK (email ~ '^[^[:space:]@]+@[^[:space:]@]+[.][^[:space:]@]+$'),
    birth_date date NOT NULL CHECK (birth_date >= DATE '1900-01-01'),
    registered_at timestamptz NOT NULL DEFAULT clock_timestamp()
);

CREATE TABLE customer_documents (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    customer_id bigint NOT NULL REFERENCES customers ON UPDATE RESTRICT ON DELETE RESTRICT,
    document_type text NOT NULL CHECK (document_type IN
        ('STUDENT_ID','PENSION_CERTIFICATE','DISABILITY_CERTIFICATE')),
    document_number varchar(100) NOT NULL CHECK (trim(document_number) <> ''),
    valid_until date,
    verification_status text NOT NULL DEFAULT 'PENDING'
        CHECK (verification_status IN ('PENDING','VERIFIED','REJECTED')),
    UNIQUE(document_type, document_number)
);

CREATE TABLE ski_passes (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    customer_id bigint NOT NULL REFERENCES customers ON UPDATE RESTRICT ON DELETE RESTRICT,
    benefit_document_id bigint REFERENCES customer_documents ON UPDATE RESTRICT ON DELETE RESTRICT,
    usage_type text NOT NULL CHECK (usage_type IN ('RIDES','DAYS','UNLIMITED')),
    usage_limit integer,
    valid_from date NOT NULL,
    valid_until date NOT NULL,
    access_level text NOT NULL DEFAULT 'STANDARD' CHECK (access_level IN ('STANDARD','VIP')),
    status text NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE','SUSPENDED','CANCELLED')),
    CONSTRAINT pass_quota CHECK (
        (usage_type='UNLIMITED' AND usage_limit IS NULL)
        OR (usage_type IN ('RIDES','DAYS') AND usage_limit IS NOT NULL AND usage_limit > 0)),
    CONSTRAINT pass_window CHECK (valid_until >= valid_from AND
        valid_until <= make_date(extract(year FROM valid_from)::int +
            (extract(month FROM valid_from)>4)::int,4,30)),
    CONSTRAINT days_fit_period CHECK (usage_type <> 'DAYS' OR usage_limit <= valid_until-valid_from+1)
);

CREATE TABLE pass_credentials (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    ski_pass_id bigint NOT NULL REFERENCES ski_passes ON UPDATE RESTRICT ON DELETE RESTRICT,
    credential_uid varchar(64) NOT NULL UNIQUE CHECK (credential_uid ~ '^[A-Z0-9_-]{3,64}$'),
    status text NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE','REPLACED','REVOKED')),
    issued_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE UNIQUE INDEX one_active_card ON pass_credentials(ski_pass_id) WHERE status = 'ACTIVE';

CREATE TABLE lifts (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name varchar(100) NOT NULL UNIQUE CHECK (trim(name)<>''),
    status text NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE','INACTIVE'))
);

CREATE TABLE turnstiles (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    lift_id bigint NOT NULL REFERENCES lifts ON UPDATE RESTRICT ON DELETE RESTRICT,
    serial_number varchar(64) NOT NULL UNIQUE CHECK (trim(serial_number)<>''),
    lane_type text NOT NULL DEFAULT 'STANDARD' CHECK (lane_type IN ('STANDARD','VIP'))
);

-- Идентификатор ски-пасса для события выводится через неизменяемую привязку карты.
CREATE TABLE access_events (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    turnstile_id bigint NOT NULL REFERENCES turnstiles ON UPDATE RESTRICT ON DELETE RESTRICT,
    credential_id bigint REFERENCES pass_credentials ON UPDATE RESTRICT ON DELETE RESTRICT,
    unknown_uid varchar(64) CHECK (unknown_uid ~ '^[A-Z0-9_-]{3,64}$'),
    device_event_id uuid NOT NULL,
    device_time timestamptz NOT NULL,
    decided_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    status text NOT NULL CHECK (status IN ('APPROVED','DENIED')),
    reason_code text CHECK (reason_code IN ('UNKNOWN_CARD','CARD_INACTIVE','BLOCKED',
        'LIFT_CLOSED','GATE_CLOSED','PASS_INACTIVE','OUT_OF_DATE','VIP_ONLY','REENTRY','LIMIT')),
    UNIQUE(turnstile_id,device_event_id),
    CONSTRAINT known_or_unknown CHECK ((credential_id IS NOT NULL AND unknown_uid IS NULL) OR
        (credential_id IS NULL AND unknown_uid IS NOT NULL)),
    CONSTRAINT decision_complete CHECK (
        (status='APPROVED' AND credential_id IS NOT NULL AND reason_code IS NULL)
        OR (status='DENIED' AND reason_code IS NOT NULL
            AND ((credential_id IS NULL) = (reason_code='UNKNOWN_CARD'))))
);

CREATE TABLE access_blocks (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    customer_id bigint REFERENCES customers ON UPDATE RESTRICT ON DELETE RESTRICT,
    ski_pass_id bigint REFERENCES ski_passes ON UPDATE RESTRICT ON DELETE RESTRICT,
    credential_id bigint REFERENCES pass_credentials ON UPDATE RESTRICT ON DELETE RESTRICT,
    reason varchar(300) NOT NULL CHECK (trim(reason)<>''),
    starts_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    ends_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    created_by varchar(100) NOT NULL CHECK (trim(created_by)<>''),
    CHECK ((customer_id IS NOT NULL AND ski_pass_id IS NULL AND credential_id IS NULL) OR
        (customer_id IS NULL AND ski_pass_id IS NOT NULL AND credential_id IS NULL) OR
        (customer_id IS NULL AND ski_pass_id IS NULL AND credential_id IS NOT NULL)),
    CHECK (ends_at IS NULL OR (customer_id IS NOT NULL AND ends_at > starts_at))
);

-- Служебный журнал, не входит в восемь сущностей.
CREATE TABLE audit_log (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    entity text NOT NULL, row_id bigint NOT NULL,
    operation text NOT NULL CHECK (operation IN ('INSERT','UPDATE','DELETE')),
    changed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    actor text NOT NULL DEFAULT session_user,
    old_data jsonb, new_data jsonb
);
CREATE INDEX documents_customer ON customer_documents(customer_id);
CREATE INDEX passes_customer ON ski_passes(customer_id);
CREATE INDEX passes_document ON ski_passes(benefit_document_id);
CREATE INDEX cards_pass ON pass_credentials(ski_pass_id);
CREATE INDEX gates_lift ON turnstiles(lift_id);
CREATE INDEX blocks_customer ON access_blocks(customer_id, starts_at) WHERE customer_id IS NOT NULL;
CREATE INDEX blocks_pass ON access_blocks(ski_pass_id) WHERE ski_pass_id IS NOT NULL;
CREATE INDEX blocks_card ON access_blocks(credential_id) WHERE credential_id IS NOT NULL;

-- Начальные данные версии 1. Вторая миграция переносит их без пересоздания таблиц.
INSERT INTO lifts(name,status) VALUES
 ('Северный склон','ACTIVE'),('Лесная трасса','ACTIVE'),('Панорама','ACTIVE'),
 ('Учебный склон','ACTIVE'),('Восточный гребень','ACTIVE'),('Долина','INACTIVE');
INSERT INTO turnstiles(lift_id,serial_number,lane_type)
SELECT l.id, 'G-'||lpad(l.id::text,2,'0')||'-'||n, CASE WHEN n=3 THEN 'VIP' ELSE 'STANDARD' END
FROM lifts l CROSS JOIN (VALUES (1),(2),(3)) AS numbers(n) ORDER BY l.id,n;
