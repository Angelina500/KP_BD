-- Последние 20 решений конкретного турникета
SELECT id,decided_at,uid,status,reason_code FROM ski.v_events
WHERE turnstile_id=:gate_id ORDER BY decided_at DESC,id DESC LIMIT 20
