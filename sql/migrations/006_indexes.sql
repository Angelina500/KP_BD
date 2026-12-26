-- Три индекса для оперативных выборок. Анализ их цены находится в tools/bench.py.
CREATE INDEX evt_card_ok ON access_events(credential_id,decided_at DESC) WHERE status='APPROVED';
CREATE INDEX evt_gate_time ON access_events(turnstile_id,decided_at DESC,id DESC);
CREATE INDEX evt_denial ON access_events(reason_code,decided_at DESC,id DESC) WHERE status='DENIED';
