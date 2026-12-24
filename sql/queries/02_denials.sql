-- Причины отказов по подъёмникам и накопленная доля самых частых причин
WITH reasons AS (
    SELECT t.lift_id,e.reason_code,count(*) AS refusals
    FROM ski.v_events e JOIN ski.turnstiles t ON t.id=e.turnstile_id
    WHERE e.status='DENIED'
    GROUP BY t.lift_id,e.reason_code
), fractions AS (
    SELECT *,sum(refusals) OVER (PARTITION BY lift_id) AS total,
        sum(refusals) OVER (PARTITION BY lift_id ORDER BY refusals DESC,reason_code
            ROWS UNBOUNDED PRECEDING) AS cumulative
    FROM reasons
)
SELECT l.name,reason_code,refusals,total,round(100.0*cumulative/total,2) AS cumulative_pct
FROM fractions f JOIN ski.lifts l ON l.id=f.lift_id
ORDER BY l.id,refusals DESC,reason_code
