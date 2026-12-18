-- Только SELECT. В DBeaver подключитесь к БД ski_resort, схема ski.
SELECT current_database(), current_user, current_setting('TimeZone');
SELECT 'customers' AS entity,count(*) AS records FROM ski.customers
UNION ALL SELECT 'customer_documents',count(*) FROM ski.customer_documents
UNION ALL SELECT 'ski_passes',count(*) FROM ski.ski_passes
UNION ALL SELECT 'pass_credentials',count(*) FROM ski.pass_credentials
UNION ALL SELECT 'lifts',count(*) FROM ski.lifts
UNION ALL SELECT 'turnstiles',count(*) FROM ski.turnstiles
UNION ALL SELECT 'access_events',count(*) FROM ski.v_events
UNION ALL SELECT 'access_blocks',count(*) FROM ski.access_blocks;
SELECT id,decided_at,turnstile_id,uid,status,reason_code
FROM ski.v_events ORDER BY id DESC LIMIT 20;
SELECT c.credential_uid,p.id,p.usage_type,p.remaining,p.last_ok
FROM ski.v_pass_usage p JOIN ski.pass_credentials c ON c.ski_pass_id=p.id
WHERE c.status='ACTIVE' AND c.credential_uid LIKE 'DEMO-%' ORDER BY p.id;
-- В исправной БД запрос не возвращает строк.
SELECT id,usage_type,remaining FROM ski.v_pass_usage WHERE remaining < 0;
