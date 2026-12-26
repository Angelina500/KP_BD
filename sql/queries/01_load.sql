-- Динамика загрузки и рейтинг подъёмников в каждый день работы
WITH daily AS (
    SELECT t.lift_id,e.ride_day,count(*) AS rides
    FROM ski.v_events e JOIN ski.turnstiles t ON t.id=e.turnstile_id
    WHERE e.status='APPROVED'
    GROUP BY t.lift_id,e.ride_day
), ranked AS (
    SELECT *,dense_rank() OVER (PARTITION BY ride_day ORDER BY rides DESC) AS place,
        lag(rides) OVER (PARTITION BY lift_id ORDER BY ride_day) AS prev_rides
    FROM daily
)
SELECT ride_day,l.name,rides,place,rides-prev_rides AS change_from_previous_active_day
FROM ranked r JOIN ski.lifts l ON l.id=r.lift_id
ORDER BY ride_day DESC,place,l.id
