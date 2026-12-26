-- Действующие абонементы, по которым ещё не катались
SELECT p.id,c.full_name,p.usage_type,p.valid_until
FROM ski.ski_passes p JOIN ski.customers c ON c.id=p.customer_id
WHERE p.status='ACTIVE' AND (now() AT TIME ZONE 'Europe/Moscow')::date BETWEEN p.valid_from AND p.valid_until
  AND NOT EXISTS (SELECT 1 FROM ski.v_events e WHERE e.ski_pass_id=p.id AND e.status='APPROVED')
ORDER BY p.valid_until,p.id
