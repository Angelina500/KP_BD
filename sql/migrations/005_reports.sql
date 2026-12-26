CREATE VIEW v_events AS
SELECT e.id,e.turnstile_id,e.credential_id,c.ski_pass_id,coalesce(c.credential_uid,e.unknown_uid) AS uid,
       e.device_event_id,e.device_time,e.decided_at,e.status,e.reason_code,
       (e.decided_at AT TIME ZONE 'Europe/Moscow')::date AS ride_day
FROM access_events e LEFT JOIN pass_credentials c ON c.id=e.credential_id;

CREATE VIEW v_pass_usage AS
WITH s AS (
    SELECT ski_pass_id,count(*) AS rides,count(DISTINCT ride_day) AS days,max(decided_at) AS last_ok
    FROM v_events WHERE status='APPROVED' GROUP BY ski_pass_id
)
SELECT p.id,p.customer_id,p.usage_type,p.usage_limit,p.valid_from,p.valid_until,p.access_level,p.status,
       p.benefit_document_id,coalesce(s.rides,0) AS rides,coalesce(s.days,0) AS days,
       p.usage_limit - CASE p.usage_type WHEN 'RIDES' THEN coalesce(s.rides,0)
                      WHEN 'DAYS' THEN coalesce(s.days,0) END AS remaining,
       s.last_ok
FROM ski_passes p LEFT JOIN s ON p.id=s.ski_pass_id;

CREATE MATERIALIZED VIEW mv_lift_daily AS
WITH totals AS (
    SELECT t.lift_id,e.ride_day,count(*) AS attempts
    FROM v_events e JOIN turnstiles t ON t.id=e.turnstile_id
    GROUP BY t.lift_id,e.ride_day
), successful AS (
    SELECT t.lift_id,e.ride_day,count(*) AS approved,count(DISTINCT e.ski_pass_id) AS visitors_passes
    FROM v_events e JOIN turnstiles t ON t.id=e.turnstile_id
    WHERE e.status='APPROVED' GROUP BY t.lift_id,e.ride_day
)
SELECT a.lift_id,a.ride_day,a.attempts,coalesce(s.approved,0) AS approved,
       a.attempts-coalesce(s.approved,0) AS denied,coalesce(s.visitors_passes,0) AS visitors_passes,
       statement_timestamp() AS refreshed_at
FROM totals a LEFT JOIN successful s ON s.lift_id=a.lift_id AND s.ride_day=a.ride_day;
CREATE UNIQUE INDEX daily_key ON mv_lift_daily(lift_id,ride_day);
