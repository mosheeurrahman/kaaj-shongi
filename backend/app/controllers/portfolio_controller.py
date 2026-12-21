from app.services import portfolio_service


async def add_portfolio(request, service_id, files, current_user, db):
    return await portfolio_service.add_portfolio(request.app.state.supabase, service_id, files, current_user, db)


async def get_portfolio(request, service_id, db):
    return await portfolio_service.get_portfolio(request.app.state.supabase, service_id, db)


async def delete_portfolio(request, service_id, portfolio_id, current_user, db):
    return await portfolio_service.delete_portfolio(request.app.state.supabase, service_id, portfolio_id, current_user, db)
