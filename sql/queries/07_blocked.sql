-- Активные карты, на которые распространяется хотя бы один запрет
SELECT k.credential_uid,p.id AS ski_pass_id,c.full_name
FROM ski.customers c JOIN ski.ski_passes p ON p.customer_id=c.id
JOIN ski.pass_credentials k ON k.ski_pass_id=p.id
WHERE k.status='ACTIVE' AND EXISTS (
    SELECT 1 FROM ski.access_blocks b
    WHERE (b.credential_id=k.id OR b.ski_pass_id=p.id OR b.customer_id=c.id)
      AND b.starts_at<=now() AND (b.ends_at IS NULL OR b.ends_at>now())
)
ORDER BY p.id
