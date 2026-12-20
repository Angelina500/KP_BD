-- Ограничения, зависящие от других строк или текущей даты.
CREATE FUNCTION check_birth_date() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.birth_date > (clock_timestamp() AT TIME ZONE 'Europe/Moscow')::date THEN
        RAISE EXCEPTION 'Дата рождения ещё не наступила' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER birth_date_guard BEFORE INSERT OR UPDATE OF birth_date ON customers
    FOR EACH ROW EXECUTE FUNCTION check_birth_date();

CREATE FUNCTION check_pass() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP='UPDATE' THEN
        IF OLD.id <> NEW.id OR OLD.customer_id <> NEW.customer_id OR
            coalesce(OLD.benefit_document_id,-1) <> coalesce(NEW.benefit_document_id,-1) OR
            OLD.usage_type <> NEW.usage_type OR
            coalesce(OLD.usage_limit,-1) <> coalesce(NEW.usage_limit,-1) OR
            OLD.valid_from <> NEW.valid_from OR OLD.valid_until <> NEW.valid_until OR
            OLD.access_level <> NEW.access_level OR
            (OLD.status='CANCELLED' AND NEW.status<>'CANCELLED') THEN
            RAISE EXCEPTION 'Условия выданного абонемента и отмена необратимы' USING ERRCODE='23514';
        END IF;
    ELSIF NEW.benefit_document_id IS NOT NULL THEN
        PERFORM 1 FROM customer_documents
        WHERE id=NEW.benefit_document_id AND customer_id=NEW.customer_id
          AND verification_status='VERIFIED'
          AND (valid_until IS NULL OR valid_until >= NEW.valid_from)
        FOR SHARE;
        IF NOT FOUND THEN
            RAISE EXCEPTION 'Проверьте владельца, срок и подтверждение льготы' USING ERRCODE='23514';
        END IF;
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER pass_guard BEFORE INSERT OR UPDATE ON ski_passes
    FOR EACH ROW EXECUTE FUNCTION check_pass();

CREATE FUNCTION check_card_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.id <> OLD.id OR NEW.ski_pass_id <> OLD.ski_pass_id OR
       NEW.credential_uid <> OLD.credential_uid OR NEW.issued_at <> OLD.issued_at OR
       (OLD.status <> 'ACTIVE' AND NEW.status <> OLD.status) THEN
        RAISE EXCEPTION 'Перепривязка и повторная активация карты запрещены' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER card_guard BEFORE UPDATE ON pass_credentials
    FOR EACH ROW EXECUTE FUNCTION check_card_change();

-- Блокирование и проверка доступа используют одни и те же строки для синхронизации.
CREATE FUNCTION lock_block_target() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
SET search_path=pg_catalog,ski,pg_temp AS $$
BEGIN
    IF NEW.customer_id IS NOT NULL THEN
        PERFORM 1 FROM customers WHERE id=NEW.customer_id FOR UPDATE;
    ELSIF NEW.ski_pass_id IS NOT NULL THEN
        PERFORM 1 FROM ski_passes WHERE id=NEW.ski_pass_id FOR UPDATE;
    ELSE
        PERFORM 1 FROM pass_credentials WHERE id=NEW.credential_id FOR UPDATE;
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER block_lock BEFORE INSERT OR UPDATE ON access_blocks
    FOR EACH ROW EXECUTE FUNCTION lock_block_target();

CREATE FUNCTION log_change() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
SET search_path=pg_catalog,ski,pg_temp AS $$
BEGIN
    INSERT INTO audit_log(entity,row_id,operation,old_data,new_data)
    VALUES(TG_TABLE_NAME,coalesce(NEW.id,OLD.id),TG_OP,to_jsonb(OLD),to_jsonb(NEW));
    RETURN NULL;
END $$;
CREATE TRIGGER pass_audit AFTER INSERT OR UPDATE OR DELETE ON ski_passes
    FOR EACH ROW EXECUTE FUNCTION log_change();
CREATE TRIGGER card_audit AFTER INSERT OR UPDATE OR DELETE ON pass_credentials
    FOR EACH ROW EXECUTE FUNCTION log_change();
CREATE TRIGGER block_audit AFTER INSERT OR UPDATE OR DELETE ON access_blocks
    FOR EACH ROW EXECUTE FUNCTION log_change();

-- Один вызов = один ски-пасс и одна карта. Если UID занят, откатятся и аудит, и абонемент.
CREATE FUNCTION issue_pass(p_customer bigint,p_uid text,p_type text,p_limit integer,
    p_start date,p_end date,p_level text,p_document bigint DEFAULT NULL)
RETURNS bigint LANGUAGE plpgsql SECURITY DEFINER
SET search_path=pg_catalog,ski,pg_temp AS $$
DECLARE pass_id bigint;
BEGIN
    INSERT INTO ski_passes(customer_id,usage_type,usage_limit,valid_from,valid_until,
                           access_level,benefit_document_id)
    VALUES(p_customer,p_type,p_limit,p_start,p_end,p_level,p_document) RETURNING id INTO pass_id;
    INSERT INTO pass_credentials(ski_pass_id,credential_uid)
    VALUES(pass_id,upper(trim(p_uid)));
    RETURN pass_id;
END $$;

CREATE FUNCTION replace_card(p_pass bigint,p_old text,p_new text) RETURNS bigint
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,ski,pg_temp AS $$
DECLARE old_id bigint; new_id bigint;
BEGIN
    PERFORM 1 FROM ski_passes WHERE id=p_pass AND status <> 'CANCELLED' FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Ски-пасс отсутствует или отменён' USING ERRCODE='P0002';
    END IF;
    UPDATE pass_credentials SET status='REPLACED'
    WHERE ski_pass_id=p_pass AND credential_uid=upper(trim(p_old)) AND status='ACTIVE'
    RETURNING id INTO old_id;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Карта уже заменена либо не относится к абонементу' USING ERRCODE='P0001';
    END IF;
    INSERT INTO access_blocks(credential_id,reason,created_by)
    VALUES(old_id,'Перевыпуск карты',session_user);
    INSERT INTO pass_credentials(ski_pass_id,credential_uid) VALUES(p_pass,upper(trim(p_new)))
    RETURNING id INTO new_id;
    RETURN new_id;
END $$;

-- Только исправление ошибочной выдачи. Любая история запрещает физическое удаление.
CREATE FUNCTION undo_issue(p_pass bigint) RETURNS bigint
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,ski,pg_temp AS $$
BEGIN
    PERFORM 1 FROM ski_passes WHERE id=p_pass FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Абонемент не найден' USING ERRCODE='P0002';
    END IF;
    DELETE FROM pass_credentials WHERE ski_pass_id=p_pass;
    DELETE FROM ski_passes WHERE id=p_pass;
    RETURN p_pass;
END $$;

-- Функция возвращает номер события. Все проверки и запись проходят в одной транзакции.
CREATE FUNCTION check_access(p_gate bigint,p_uid text,p_uuid uuid,p_device_time timestamptz)
RETURNS bigint LANGUAGE plpgsql SECURITY DEFINER
SET search_path=pg_catalog,ski,pg_temp AS $$
DECLARE
    gate_lift bigint; gate_type text; gate_open boolean; lift_status text;
    card_id bigint; pass_id bigint; card_status text;
    customer_id_value bigint; pass_status text; pass_type text; pass_level text;
    pass_start date; pass_end date; pass_limit integer;
    event_id bigint; previous_uid text; previous_time timestamptz;
    decision_time timestamptz; local_day date; last_ok timestamptz;
    reason text; used bigint; today_used boolean;
    uid text := upper(trim(p_uid));
    unknown_uid_value text; decision text;
BEGIN
    -- Блокировка строки турникета исключает повторную запись одного сетевого сообщения.
    SELECT lift_id,lane_type,in_service INTO gate_lift,gate_type,gate_open
    FROM turnstiles WHERE id=p_gate FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Турникет не найден' USING ERRCODE='P0002';
    END IF;
    SELECT e.id,coalesce(e.unknown_uid,c.credential_uid),e.device_time
    INTO event_id,previous_uid,previous_time
    FROM access_events e LEFT JOIN pass_credentials c ON c.id=e.credential_id
    WHERE e.turnstile_id=p_gate AND e.device_event_id=p_uuid;
    IF FOUND THEN
        IF uid IS NULL OR p_device_time IS NULL OR
           previous_uid <> uid OR previous_time <> p_device_time THEN
            RAISE EXCEPTION 'UUID уже использован для другого запроса' USING ERRCODE='P0001';
        END IF;
        RETURN event_id;
    END IF;

    SELECT status INTO lift_status FROM lifts WHERE id=gate_lift FOR SHARE;
    SELECT id,ski_pass_id INTO card_id,pass_id FROM pass_credentials WHERE credential_uid=uid;
    IF FOUND THEN
        -- Две разные карты или два входа одного абонемента проверяются последовательно.
        SELECT customer_id,status,usage_type,access_level,valid_from,valid_until,usage_limit
        INTO customer_id_value,pass_status,pass_type,pass_level,pass_start,pass_end,pass_limit
        FROM ski_passes WHERE id=pass_id FOR UPDATE;
        SELECT id,status INTO card_id,card_status FROM pass_credentials
        WHERE credential_uid=uid AND ski_pass_id=pass_id FOR SHARE;
        IF card_id IS NOT NULL THEN
            PERFORM 1 FROM customers WHERE id=customer_id_value FOR SHARE;
        END IF;
    END IF;
    decision_time := clock_timestamp();
    local_day := (decision_time AT TIME ZONE 'Europe/Moscow')::date;
    IF card_id IS NULL THEN reason := 'UNKNOWN_CARD';
    ELSIF NOT gate_open THEN reason := 'GATE_CLOSED';
    ELSIF lift_status <> 'ACTIVE' THEN reason := 'LIFT_CLOSED';
    ELSIF EXISTS (
        SELECT 1 FROM access_blocks b
        WHERE (b.customer_id=customer_id_value OR b.ski_pass_id=pass_id OR b.credential_id=card_id)
          AND b.starts_at <= decision_time AND (b.ends_at IS NULL OR b.ends_at > decision_time)
    ) THEN reason := 'BLOCKED';
    ELSIF card_status <> 'ACTIVE' THEN reason := 'CARD_INACTIVE';
    ELSIF pass_status <> 'ACTIVE' THEN reason := 'PASS_INACTIVE';
    ELSIF local_day NOT BETWEEN pass_start AND pass_end THEN reason := 'OUT_OF_DATE';
    ELSIF gate_type='VIP' AND pass_level <> 'VIP' THEN reason := 'VIP_ONLY';
    ELSE
        -- Последний успешный проход и число поездок берём из единого журнала.
        SELECT max(e.decided_at),count(*) INTO last_ok,used
        FROM access_events e JOIN pass_credentials c ON c.id=e.credential_id
        WHERE c.ski_pass_id=pass_id AND e.status='APPROVED';
        IF last_ok > decision_time - interval '5 minutes' THEN reason := 'REENTRY';
        ELSIF pass_type='RIDES' AND used>=pass_limit THEN reason := 'LIMIT';
        ELSIF pass_type='DAYS' THEN
            SELECT EXISTS (
                SELECT 1 FROM access_events e JOIN pass_credentials c ON c.id=e.credential_id
                WHERE c.ski_pass_id=pass_id AND e.status='APPROVED'
                AND (e.decided_at AT TIME ZONE 'Europe/Moscow')::date=local_day
            ) INTO today_used;
            IF NOT today_used THEN
                SELECT count(DISTINCT (e.decided_at AT TIME ZONE 'Europe/Moscow')::date)
                INTO used FROM access_events e JOIN pass_credentials c ON c.id=e.credential_id
                WHERE c.ski_pass_id=pass_id AND e.status='APPROVED';
                IF used>=pass_limit THEN reason := 'LIMIT'; END IF;
            END IF;
        END IF;
    END IF;
    IF card_id IS NULL THEN unknown_uid_value := uid; END IF;
    IF reason IS NULL THEN decision := 'APPROVED'; ELSE decision := 'DENIED'; END IF;
    INSERT INTO access_events(turnstile_id,credential_id,unknown_uid,device_event_id,
                              device_time,decided_at,status,reason_code)
    VALUES(p_gate,card_id,unknown_uid_value,p_uuid,p_device_time,decision_time,decision,reason)
    RETURNING id INTO event_id;
    RETURN event_id;
END $$;
