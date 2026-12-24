-- Изолированная БД tools/bench.py. Не более 100 дней на карту за сезон.
WITH RECURSIVE numbers(i) AS (SELECT 1 UNION ALL SELECT i+1 FROM numbers WHERE i<%(cards)s)
INSERT INTO ski.customers(full_name,phone,birth_date,registered_at)
SELECT 'Посетитель '||i,'+750'||lpad(i::text,8,'0'),DATE '1975-01-01'+(i*67%%10800),
       TIMESTAMPTZ '2024-12-01 09:00+03'
FROM numbers ORDER BY i;
INSERT INTO ski.ski_passes(customer_id,usage_type,valid_from,valid_until)
SELECT id,'UNLIMITED',DATE '2025-01-01',DATE '2025-04-30'
FROM ski.customers WHERE phone LIKE '+750%%' ORDER BY id;
INSERT INTO ski.pass_credentials(ski_pass_id,credential_uid,issued_at)
SELECT p.id,'PERF-'||row_number() OVER (ORDER BY p.id),TIMESTAMPTZ '2025-01-01 07:10+03'
FROM ski.ski_passes p JOIN ski.customers x ON x.id=p.customer_id
WHERE x.phone LIKE '+750%%' ORDER BY p.id;
WITH RECURSIVE numbers(i) AS (SELECT 0 UNION ALL SELECT i+1 FROM numbers WHERE i<%(rows)s-1),
attempts AS (
    SELECT i,1+(i %% %(cards)s) AS card_no,1+(i %% 5)*3+(i/5 %% 2) AS gate,
           TIMESTAMPTZ '2025-01-01 08:00+03'+(i/%(cards)s)*interval '1 day'
             +(i*61 %% 28800)*interval '1 sec' AS t,
           i %% 47=0 AS unknown,i %% 13=0 AS vip
    FROM numbers
)
INSERT INTO ski.access_events(turnstile_id,credential_id,unknown_uid,device_event_id,device_time,
                              decided_at,status,reason_code)
SELECT CASE WHEN vip THEN 3 ELSE gate END,CASE WHEN NOT unknown THEN c.id END,
       CASE WHEN unknown THEN 'UNKNOWN-'||i END,('00000000-0000-0000-0002-'||lpad(i::text,12,'0'))::uuid,t-interval '50 ms',t,
       CASE WHEN unknown OR vip THEN 'DENIED' ELSE 'APPROVED' END,
       CASE WHEN unknown THEN 'UNKNOWN_CARD' WHEN vip THEN 'VIP_ONLY' END
FROM attempts JOIN ski.pass_credentials c ON c.credential_uid='PERF-'||card_no ORDER BY t,i;
