-- Все объекты принадлежат ski_owner (NOLOGIN), у приложения нет прав DDL.
REVOKE ALL ON SCHEMA public FROM PUBLIC;
REVOKE ALL ON ALL TABLES IN SCHEMA ski FROM PUBLIC, ski_app;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA ski FROM PUBLIC, ski_app;
REVOKE EXECUTE ON ALL FUNCTIONS IN SCHEMA ski FROM PUBLIC, ski_app;
GRANT USAGE ON SCHEMA ski TO ski_app;
GRANT SELECT,INSERT,DELETE ON customers,customer_documents,lifts,turnstiles TO ski_app;
GRANT UPDATE(full_name,phone,email,birth_date) ON customers TO ski_app;
GRANT UPDATE(verification_status,valid_until) ON customer_documents TO ski_app;
GRANT UPDATE(name,status) ON lifts TO ski_app;
GRANT UPDATE(lane_type,in_service) ON turnstiles TO ski_app;
GRANT SELECT ON ski_passes,pass_credentials,access_events,access_blocks,v_events,v_pass_usage,mv_lift_daily TO ski_app;
GRANT UPDATE(status) ON ski_passes TO ski_app;
GRANT INSERT(customer_id,ski_pass_id,credential_id,reason,created_by,ends_at) ON access_blocks TO ski_app;
GRANT UPDATE(ends_at) ON access_blocks TO ski_app;
GRANT EXECUTE ON FUNCTION issue_pass(bigint,text,text,integer,date,date,text,bigint),
   replace_card(bigint,text,text),undo_issue(bigint),check_access(bigint,text,uuid,timestamptz) TO ski_app;
