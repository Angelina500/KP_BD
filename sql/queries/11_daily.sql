-- Суточная сводка, с отметкой времени обновления
SELECT d.ride_day,l.name,d.attempts,d.approved,d.denied,d.visitors_passes,d.refreshed_at
FROM ski.mv_lift_daily d JOIN ski.lifts l ON l.id=d.lift_id
ORDER BY d.ride_day DESC,d.lift_id
