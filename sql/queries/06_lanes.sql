-- Нагрузка всех турникетов, включая не использовавшиеся
WITH all_events AS (
    SELECT turnstile_id,count(*) AS attempts FROM ski.access_events GROUP BY turnstile_id
), successful AS (
    SELECT turnstile_id,count(*) AS approved FROM ski.access_events
    WHERE status='APPROVED' GROUP BY turnstile_id
)
SELECT t.id,l.name,t.serial_number,t.lane_type,t.in_service,
    coalesce(a.attempts,0) AS attempts,coalesce(s.approved,0) AS approved,
    coalesce(a.attempts,0)-coalesce(s.approved,0) AS denied
FROM ski.lifts l JOIN ski.turnstiles t ON t.lift_id=l.id
LEFT JOIN all_events a ON a.turnstile_id=t.id
LEFT JOIN successful s ON s.turnstile_id=t.id
ORDER BY attempts DESC,t.id
