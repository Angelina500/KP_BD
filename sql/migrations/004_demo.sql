-- История фиксирована. У учебных карт срок определяется в день первого развёртывания.
WITH RECURSIVE numbers(i) AS (SELECT 1 UNION ALL SELECT i+1 FROM numbers WHERE i<240)
INSERT INTO customers(full_name,phone,email,birth_date,registered_at)
SELECT (ARRAY['Иван Петров','Мария Соколова','Анна Морозова','Денис Климов','Вера Носова',
              'Илья Лебедев','Ксения Орлова','Олег Миронов','Елена Белова','Павел Романов'])[1+(i-1)%10],
       '+7999'||lpad(i::text,7,'0'), 'guest'||i||'@example.org',
       DATE '1960-01-01'+((i*149)%18000),
       TIMESTAMPTZ '2024-12-01 09:00+03'+i*interval '3 minutes'
FROM numbers ORDER BY i;
INSERT INTO customer_documents(customer_id,document_type,document_number,valid_until,verification_status)
SELECT id,CASE WHEN birth_date>'2001-01-01' THEN 'STUDENT_ID'
            WHEN birth_date<'1965-01-01' THEN 'PENSION_CERTIFICATE' ELSE 'DISABILITY_CERTIFICATE' END,
       'DOC-'||id, DATE '2025-12-31',
       CASE WHEN id%5=0 THEN 'PENDING' WHEN id%9=0 THEN 'REJECTED' ELSE 'VERIFIED' END
FROM customers WHERE id%3=0 ORDER BY id;

INSERT INTO ski_passes(customer_id,usage_type,usage_limit,valid_from,valid_until,access_level,benefit_document_id)
SELECT c.id, (ARRAY['DAYS','RIDES','UNLIMITED'])[1+c.id%3],
       (ARRAY[5,12,NULL]::integer[])[1+c.id%3], DATE '2025-01-01', DATE '2025-04-30',
       CASE WHEN c.id%4=0 THEN 'VIP' ELSE 'STANDARD' END, d.id
FROM customers c LEFT JOIN customer_documents d ON d.customer_id=c.id AND d.verification_status='VERIFIED'
ORDER BY c.id;
INSERT INTO pass_credentials(ski_pass_id,credential_uid,issued_at)
SELECT id,'HIST-'||id,TIMESTAMPTZ '2025-01-01 07:00+03' FROM ski_passes ORDER BY id;

-- Один день на две поездки. Восьмая попытка у части гостей приходится на VIP-вход.
WITH RECURSIVE guests(i) AS (SELECT 1 UNION ALL SELECT i+1 FROM guests WHERE i<240),
trips(j) AS (SELECT 1 UNION ALL SELECT j+1 FROM trips WHERE j<8),
hist AS (
    SELECT i,j, ((i+j)%5)*3+1+(j%2) gate,
        TIMESTAMPTZ '2025-01-03 08:00+03'+((i%24)+(j-1)/2*3)*interval '1 day'
        +((i*13)%420)*interval '1 minute'+(j%2)*interval '40 minutes' t,
        (j=8 AND i%4<>0 AND i%5=0) denied
    FROM guests CROSS JOIN trips
)
INSERT INTO access_events(turnstile_id,credential_id,device_event_id,device_time,decided_at,status,reason_code)
SELECT CASE WHEN denied THEN 3 WHEN i%4=0 AND j=3 THEN 6 ELSE gate END,i,
       ('00000000-0000-0000-0001-'||lpad((i*10+j)::text,12,'0'))::uuid,t-interval '60 ms',t,
       CASE WHEN denied THEN 'DENIED' ELSE 'APPROVED' END,
       CASE WHEN denied THEN 'VIP_ONLY' END
FROM hist ORDER BY t,i,j;
-- В истории сохранены старые карты и закончившиеся ограничения.
UPDATE pass_credentials SET status='REPLACED' WHERE id IN (5,10,15);
INSERT INTO pass_credentials(ski_pass_id,credential_uid,issued_at)
SELECT id,'RENEW-'||id,TIMESTAMPTZ '2025-03-01 12:00+03' FROM ski_passes WHERE id IN (5,10,15) ORDER BY id;
INSERT INTO access_blocks(customer_id,reason,created_by,starts_at,ends_at,created_at)
SELECT id,'Проверка данных','demo',TIMESTAMPTZ '2025-03-02 09:00+03',
       TIMESTAMPTZ '2025-03-04 09:00+03',TIMESTAMPTZ '2025-03-02 08:00+03'
FROM customers WHERE id%20=0;
-- Карты для живой демонстрации. Даты подстраиваются под календарь в момент установки.
DO $$
DECLARE d date := (now() AT TIME ZONE 'Europe/Moscow')::date;
        last_day date := make_date(extract(year FROM d)::int+(extract(month FROM d)>4)::int,4,30);
        blocked_id bigint;
BEGIN
    PERFORM issue_pass(1,'DEMO-10','RIDES',10,d,last_day,'STANDARD');
    PERFORM issue_pass(2,'DEMO-VIP','UNLIMITED',NULL,d,last_day,'VIP');
    PERFORM issue_pass(3,'DEMO-DAY','DAYS',least(7,last_day-d+1),d,last_day,'STANDARD');
    SELECT issue_pass(4,'DEMO-STOP','RIDES',3,d,last_day,'STANDARD') INTO blocked_id;
    INSERT INTO access_blocks(ski_pass_id,reason,created_by)
    VALUES(blocked_id,'Возврат абонемента','demo');
    PERFORM issue_pass(5,'DEMO-LAST','RIDES',1,d,last_day,'STANDARD');
END $$;
