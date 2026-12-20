from fastapi import APIRouter

from app.routes.admin_routes import router as admin_router
from app.routes.assistant_routes import router as assistant_router
from app.routes.booking_request_routes import router as booking_request_router
from app.routes.health_routes import router as health_router
from app.routes.auth_routes import router as auth_router
from app.routes.booking_routes import router as booking_router
from app.routes.invoice_routes import router as invoice_router
from app.routes.payment_routes import router as payment_router
from app.routes.service_routes import router as service_router
from app.routes.customer_routes import router as customer_router
from app.routes.portfolio_routes import router as portfolio_router
from app.routes.verification_routes import router as verification_router
from app.routes.provider_earnings_routes import router as provider_earnings_router
from app.routes.provider_service_routes import router as provider_service_router
# Feature 1.4: Service Search & Discovery — Member 4 (Fuad)
from app.routes.search_routes import router as search_router

from app.routes.scheduling_routes import router as scheduling_router

# Feature 2.1: Calendar Synchronization — Member 4 (Fuad)
from app.routes.calendar_routes import router as calendar_router
# Feature 3.3: Real-Time Customer-Provider Communication — Member 4 (Fuad)
from app.routes.chat_routes import router as chat_router
# Feature 4.4: Rating and Review System — Member 4 (Fuad)
from app.routes.review_routes import router as review_router

# Feature 2.3: Location Discovery — Pushpita
from app.routes.location_routes import router as location_router

# Provider Edit Profile — Pushpita
from app.routes.provider_profile_routes import router as provider_profile_router


router = APIRouter()

router.include_router(health_router)
router.include_router(auth_router)
router.include_router(admin_router)
router.include_router(booking_router)
router.include_router(payment_router)
router.include_router(invoice_router)
router.include_router(booking_request_router)
router.include_router(service_router)
router.include_router(customer_router)
router.include_router(portfolio_router)
router.include_router(search_router)
router.include_router(scheduling_router)
router.include_router(calendar_router)
router.include_router(chat_router)
router.include_router(review_router)
router.include_router(location_router)
router.include_router(provider_profile_router)
router.include_router(provider_earnings_router)
router.include_router(verification_router)
router.include_router(provider_service_router)
router.include_router(assistant_router)
