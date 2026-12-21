import VerifiedBadge from "../../components/VerifiedBadge.jsx";
import { Link } from "react-router-dom";
import { formatBookingAmount } from "../../utils/bookingFormatting.js";

export default function AssistantMessage({ message }) {
  const isCustomer = message.role === "customer";
  const guidance = message.guidance;
  const followUpQuestions = [];

  // Gemini often includes the same questions in its reply text.
  for (const question of guidance?.follow_up_questions ?? []) {
    if (!message.content.includes(question)) followUpQuestions.push(question);
  }

  return (
    <article className="assistant-message" data-role={message.role}>
      <div className="assistant-message__bubble">
        <strong className="assistant-message__author">
          {isCustomer && "You"}
          {!isCustomer && "KaajShongi Assistant"}
        </strong>
        <p className="assistant-message__text" dir="auto">{message.content}</p>
        {followUpQuestions.length > 0 && (
          <ul className="assistant-message__guidance">
            {followUpQuestions.map((question, index) => <li key={index} dir="auto">{question}</li>)}
          </ul>
        )}
        {guidance?.possible_causes.length > 0 && (
          <div className="assistant-message__guidance">
            <strong>Possible causes</strong>
            <ul>
              {guidance.possible_causes.map((cause, index) => <li key={index} dir="auto">{cause}</li>)}
            </ul>
          </div>
        )}
      </div>

      {message.recommendations.length > 0 && (
        <div className="assistant-recommendations">
          <h3>Recommended services</h3>
          <ul>
            {message.recommendations.map((service) => (
              <li key={service.service_id} className="assistant-recommendation">
                <div className="assistant-recommendation__heading">
                  <strong dir="auto">{service.service_name}</strong>
                  <span>{formatBookingAmount(service.price)}</span>
                </div>
                <p dir="auto">
                  <Link to={`/customer/providers/${encodeURIComponent(service.provider_id)}`}>{service.provider_name}</Link>
                  {service.is_verified && <VerifiedBadge />} · {service.category_name}
                </p>
                <p dir="auto">{service.reason}</p>
                {service.is_available && (
                  <Link to={`/customer/services/${encodeURIComponent(service.service_id)}`}
                    aria-label={`View service: ${service.service_name}`}>
                    View service
                  </Link>
                )}
                {!service.is_available && <strong className="assistant-note">Listing unavailable</strong>}
              </li>
            ))}
          </ul>
        </div>
      )}
      {guidance?.outcome === "ready_to_match" && message.recommendations.length === 0 && (
        <p className="assistant-note">No matching listings found. <Link to="/customer/search">Browse services</Link></p>
      )}
    </article>
  );
}
