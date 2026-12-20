from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.marketplace_service import DISTANCE_JOIN, RECOMMENDED
from app.schemas.assistant_schema import AssistantLanguage, GeminiAssistantReply


RECOMMENDATION_LIMIT = 3
# Respect the customer's saved location when matching new suggestions.
PROVIDER_JOIN = """
    JOIN providers p ON p.id = services.provider_id
    JOIN provider_verification_metrics m ON m.provider_id = p.id
    JOIN ai_sessions conversation ON conversation.id = :session_id
    JOIN customers origin ON origin.id = conversation.customer_id
""" + DISTANCE_JOIN
COVERAGE = "(origin.latitude IS NULL OR d.distance_km <= 10)"
COMMON_WORDS = [
    "about", "after", "and", "are", "can", "cannot", "does", "fix", "for", "from", "get", "have",
    "help", "into", "need", "not", "please", "problem", "repair", "replace", "service", "that", "the",
    "this", "want", "was", "what", "when", "where", "will", "with", "work", "you", "your",
    "আমার", "করতে", "কাজ", "চাই", "জন্য", "সেবা", "হবে",
]


async def find_service_matches(db: AsyncSession, session_id: UUID, category_id: UUID, search_terms: list[str]):
    # Treat punctuation and repeated spaces as word separators in both the search and the catalog.
    result = await db.execute(text(f"""
        WITH terms AS (
            SELECT term,
                   trim(regexp_replace(lower(term), '[[:space:][:punct:]]+', ' ', 'g')) AS words
            FROM unnest(CAST(:search_terms AS text[])) AS search(term)
        )
        SELECT services.service_id, best_match.term
        FROM services
        {PROVIDER_JOIN}
        JOIN categories ON categories.id = services.category_id
        CROSS JOIN LATERAL (
            SELECT trim(regexp_replace(lower(services.service_name), '[[:space:][:punct:]]+', ' ', 'g')) AS name,
                   trim(regexp_replace(lower(coalesce(services.description, '')),
                                       '[[:space:][:punct:]]+', ' ', 'g')) AS description
        ) AS listing
        JOIN LATERAL (
            SELECT term,
                CASE
                    WHEN listing.name = words THEN 4
                    WHEN strpos(' ' || listing.name || ' ', ' ' || words || ' ') > 0 THEN 3
                    WHEN strpos(' ' || listing.description || ' ', ' ' || words || ' ') > 0 THEN 2
                    WHEN NOT EXISTS (
                        SELECT 1 FROM unnest(string_to_array(words, ' ')) AS search(word)
                        WHERE strpos(' ' || listing.name || ' ' || listing.description || ' ', ' ' || word || ' ') = 0
                    ) THEN 1
                    ELSE 0
                END AS score
            FROM terms
            WHERE words <> ''
            ORDER BY score DESC, length(words) DESC, term
            LIMIT 1
        ) AS best_match ON best_match.score > 0
        WHERE services.category_id = :category_id AND services.active = TRUE AND categories.active = TRUE
        AND {COVERAGE}
        ORDER BY {RECOMMENDED}, best_match.score DESC, lower(services.service_name), services.service_id
        LIMIT :limit
        FOR SHARE OF services, categories
    """), {
        "session_id": session_id, "category_id": category_id,
        "search_terms": search_terms, "limit": RECOMMENDATION_LIMIT,
    })
    return result.mappings().all()


async def find_fallback_matches(db: AsyncSession, session_id: UUID, category_id: UUID | None, search_text: str):
    # Look across active categories when Gemini's category or exact wording produces no listings.
    result = await db.execute(text(f"""
        WITH keywords AS (
            SELECT DISTINCT word
            FROM regexp_split_to_table(lower(:search_text), '[[:space:][:punct:]]+') AS tokens(word)
            WHERE char_length(word) >= 3 AND word <> ALL(CAST(:common_words AS text[]))
        )
        SELECT services.service_id, matches.term
        FROM services
        {PROVIDER_JOIN}
        JOIN categories ON categories.id = services.category_id
        CROSS JOIN LATERAL (
            SELECT regexp_split_to_array(lower(services.service_name), '[[:space:][:punct:]]+') AS title_words,
                   regexp_split_to_array(lower(coalesce(services.description, '')),
                                         '[[:space:][:punct:]]+') AS description_words
        ) AS listing
        CROSS JOIN LATERAL (
            SELECT count(*) FILTER (WHERE word = ANY(listing.title_words)) AS title_hits,
                   count(*) AS total_hits,
                   string_agg(word, ', ' ORDER BY word) AS term
            FROM keywords
            WHERE word = ANY(listing.title_words) OR word = ANY(listing.description_words)
        ) AS matches
        WHERE services.active = TRUE AND categories.active = TRUE
          AND matches.title_hits >= 1 AND matches.total_hits >= 2
        AND {COVERAGE}
        ORDER BY (services.category_id = CAST(:category_id AS uuid)) DESC NULLS LAST,
                 {RECOMMENDED}, matches.title_hits DESC, matches.total_hits DESC,
                 lower(services.service_name), services.service_id
        LIMIT :limit
        FOR SHARE OF services, categories
    """), {
        "category_id": category_id,
        "session_id": session_id,
        "search_text": search_text,
        "common_words": COMMON_WORDS,
        "limit": RECOMMENDATION_LIMIT,
    })
    return result.mappings().all()


def recommendation_reason(search_term: str, language: AssistantLanguage) -> str:
    if language in ("bn", "mixed"):
        return f'এই সেবার নাম বা বিবরণ আপনার সমস্যার জন্য খোঁজা “{search_term}” শব্দের সঙ্গে মেলে।'
    return f'The service name or description matches “{search_term}”.'


async def save_recommendations(
    db: AsyncSession, session_id: UUID, assistant_message_id: UUID, reply: GeminiAssistantReply, customer_message: str,
):
    if reply.outcome != "ready_to_match":
        return []

    matches = []
    category_id = None
    if reply.category_id is not None:
        category_id = UUID(reply.category_id)
        if reply.search_terms:
            matches = await find_service_matches(db, session_id, category_id, reply.search_terms)
    if not matches:
        search_text = " ".join([customer_message, *reply.search_terms])
        matches = await find_fallback_matches(db, session_id, category_id, search_text)
    if not matches:
        return []

    recommendation_rows = []
    for rank, match in enumerate(matches, start=1):
        recommendation_rows.append({
            "session_id": session_id,
            "message_id": assistant_message_id,
            "service_id": match["service_id"],
            "reason": recommendation_reason(match["term"], reply.language),
            "rank": rank,
        })

    # The caller's transaction commits these rows together with both messages.
    await db.execute(text("""
        INSERT INTO service_recommendations (session_id, message_id, service_id, reason, rank)
        VALUES (:session_id, :message_id, :service_id, :reason, :rank)
    """), recommendation_rows)
    recommendations = await load_recommendations(db, session_id, [assistant_message_id])
    return recommendations.get(assistant_message_id, [])


async def load_recommendations(db: AsyncSession, session_id: UUID, assistant_message_ids: list[UUID]):
    if not assistant_message_ids:
        return {}

    # Read current listing information while keeping the saved ranking and reason.
    result = await db.execute(text("""
        SELECT recommendations.message_id, recommendations.rank, recommendations.reason,
               services.service_id, services.service_name, services.price,
               providers.id AS provider_id, providers.name AS provider_name, m.is_verified,
               categories.id AS category_id, categories.name AS category_name,
               (services.active AND categories.active) AS is_available
        FROM service_recommendations AS recommendations
        JOIN services ON services.service_id = recommendations.service_id
        JOIN providers ON providers.id = services.provider_id
        JOIN provider_verification_metrics m ON m.provider_id = providers.id
        JOIN categories ON categories.id = services.category_id
        WHERE recommendations.session_id = :session_id
          AND recommendations.message_id = ANY(CAST(:message_ids AS uuid[]))
        ORDER BY recommendations.message_id, recommendations.rank
    """), {"session_id": session_id, "message_ids": assistant_message_ids})
    recommendations_by_message = {}
    for row in result.mappings():
        recommendation = dict(row)
        message_id = recommendation.pop("message_id")
        if message_id not in recommendations_by_message:
            recommendations_by_message[message_id] = []
        recommendations_by_message[message_id].append(recommendation)
    return recommendations_by_message
