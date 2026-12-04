export function matchesBookingQuote(quote, providerId, serviceIds) {
  if (quote?.provider_id !== providerId || !Array.isArray(quote.services)) return false;

  const quotedIds = new Set(quote.services.map((service) => service?.service_id));
  return serviceIds.length > 0 &&
    new Set(serviceIds).size === serviceIds.length &&
    quote.services.length === serviceIds.length &&
    quotedIds.size === serviceIds.length &&
    serviceIds.every((id) => quotedIds.has(id));
}

export function isBookingQuoteResponse(quote, providerId, serviceIds) {
  return matchesBookingQuote(quote, providerId, serviceIds) &&
    typeof quote.quote_token === "string" && Boolean(quote.quote_token.trim()) &&
    typeof quote.expires_at === "string" && Number.isFinite(Date.parse(quote.expires_at)) &&
    ["subtotal", "platform_fee", "tax_amount", "total_amount"].every((field) => typeof quote[field] === "string") &&
    quote.services.every((service) => typeof service.service_name === "string" && typeof service.agreed_price === "string");
}

export function isBookingQuoteExpired(expiresAt, now = Date.now()) {
  const expiration = Date.parse(expiresAt);
  return !Number.isFinite(expiration) || now >= expiration;
}
