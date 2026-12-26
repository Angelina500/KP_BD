-- Последние 20 инцидентов выбранного вида
SELECT id,turnstile_id,decided_at,uid,reason_code FROM ski.v_events
WHERE status='DENIED' AND reason_code=:reason ORDER BY decided_at DESC,id DESC LIMIT 20
