-- Абонементы с историей перевыпусков
SELECT p.id,c.full_name,count(*) AS cards,
       (SELECT a.credential_uid FROM ski.pass_credentials a
        WHERE a.ski_pass_id=p.id AND a.status='ACTIVE') AS active_uid,
       max(k.issued_at) AS latest_issue
FROM ski.ski_passes p JOIN ski.customers c ON c.id=p.customer_id
JOIN ski.pass_credentials k ON k.ski_pass_id=p.id
GROUP BY p.id,c.full_name HAVING count(*)>1
ORDER BY cards DESC,p.id
