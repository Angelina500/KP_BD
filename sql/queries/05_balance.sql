-- Остатки поездок и дней с учётом всех предыдущих карт
SELECT p.id,c.full_name,p.usage_type,p.usage_limit,p.rides,p.days,p.remaining,p.last_ok,p.valid_until
FROM ski.v_pass_usage p JOIN ski.customers c ON c.id=p.customer_id
WHERE p.usage_type IN ('DAYS','RIDES')
ORDER BY p.valid_until DESC,p.remaining,p.id
