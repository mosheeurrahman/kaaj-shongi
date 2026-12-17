
BEGIN;

-- =====================================================
-- 1. AI SESSIONS
-- =====================================================

CREATE TABLE ai_sessions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    customer_id UUID NOT NULL
        REFERENCES customers(id) ON DELETE CASCADE,

    title VARCHAR(150) NOT NULL DEFAULT 'New conversation',

    language VARCHAR(10)
        CHECK (language IN ('en', 'bn', 'mixed')),

    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT ai_sessions_title_not_blank
        CHECK (LENGTH(TRIM(title)) > 0)
);


-- =====================================================
-- 2. AI MESSAGES
-- =====================================================

CREATE TABLE ai_messages (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    session_id UUID NOT NULL
        REFERENCES ai_sessions(id) ON DELETE CASCADE,

    role VARCHAR(12) NOT NULL
        CHECK (role IN ('customer', 'assistant')),

    content TEXT NOT NULL
        CHECK (LENGTH(TRIM(content)) > 0),

    language VARCHAR(10) NOT NULL
        CHECK (language IN ('en', 'bn', 'mixed')),

    structured_data JSONB,

    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT ai_messages_session_id_unique
        UNIQUE (session_id, id)
);


-- =====================================================
-- 3. SERVICE RECOMMENDATIONS
-- =====================================================

CREATE TABLE service_recommendations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    session_id UUID NOT NULL,
    message_id UUID NOT NULL,

    service_id UUID NOT NULL
        REFERENCES services(service_id) ON DELETE RESTRICT,

    reason TEXT NOT NULL
        CHECK (LENGTH(TRIM(reason)) > 0),

    rank SMALLINT NOT NULL
        CHECK (rank > 0),

    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT service_recommendations_message_fk
        FOREIGN KEY (session_id, message_id)
        REFERENCES ai_messages(session_id, id)
        ON DELETE CASCADE,

    CONSTRAINT service_recommendations_unique_service
        UNIQUE (message_id, service_id),

    CONSTRAINT service_recommendations_unique_rank
        UNIQUE (message_id, rank)
);


-- =====================================================
-- 4. INDEXES
-- =====================================================

CREATE INDEX idx_ai_sessions_customer
    ON ai_sessions(customer_id, updated_at DESC);

CREATE INDEX idx_ai_messages_session
    ON ai_messages(session_id, created_at);

CREATE INDEX idx_service_recommendations_session
    ON service_recommendations(session_id, created_at DESC);

CREATE INDEX idx_service_recommendations_service
    ON service_recommendations(service_id);


COMMIT;
