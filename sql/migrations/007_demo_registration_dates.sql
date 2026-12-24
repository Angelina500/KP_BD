-- Распределяем даты регистрации 240 демонстрационных клиентов
-- по 30 дням декабря 2024 года, до начала истории проходов.
WITH demo_dates AS (
    SELECT i,
           TIMESTAMPTZ '2024-12-01 09:00:00+03'
               + i * INTERVAL '3 minutes' AS old_registered_at,
           TIMESTAMPTZ '2024-12-01 08:30:00+03'
               + ((i - 1) / 8) * INTERVAL '1 day'
               + ((i * 47) % 570) * INTERVAL '1 minute'
               + ((i * 13) % 60) * INTERVAL '1 second' AS new_registered_at
    FROM generate_series(1, 240) AS n(i)
)
UPDATE ski.customers AS c
SET registered_at = d.new_registered_at
FROM demo_dates AS d
WHERE c.id = d.i
  AND c.registered_at = d.old_registered_at;
