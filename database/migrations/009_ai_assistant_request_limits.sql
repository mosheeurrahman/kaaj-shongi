BEGIN;

CREATE TABLE ai_session_requests (
    session_id UUID PRIMARY KEY REFERENCES ai_sessions(id) ON DELETE CASCADE,
    request_id UUID NOT NULL,
    expires_at TIMESTAMPTZ NOT NULL
);

-- Keep the request window at account level so deleting a chat does not reset it.
CREATE TABLE ai_customer_request_limits (
    customer_id UUID PRIMARY KEY REFERENCES customers(id) ON DELETE CASCADE,
    request_times TIMESTAMPTZ[] NOT NULL DEFAULT '{}'
);

COMMIT;
