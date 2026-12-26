-- Время последнего успешного прохода по всем картам абонемента
SELECT max((SELECT e.decided_at FROM ski.access_events e
            WHERE e.credential_id=c.id AND e.status='APPROVED'
            ORDER BY e.decided_at DESC LIMIT 1)) AS last_ok
FROM ski.pass_credentials c WHERE c.ski_pass_id=:pass_id
