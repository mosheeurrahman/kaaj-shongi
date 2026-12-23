import { useState } from "react";
import { deactivateService, reactivateService } from "../services/providerService.js";

// The dashboard reloads both lists. My Services only needs to remove the deactivated card.
export function useServiceStatus(onChanged, setError) {
  const [processingServiceId, setProcessingServiceId] = useState(null);

  async function changeStatus(serviceId, active) {
    setProcessingServiceId(serviceId);
    setError("");
    try {
      if (active) await reactivateService(serviceId);
      else await deactivateService(serviceId);
      await onChanged(serviceId);
    } catch (err) {
      const action = active ? "reactivate" : "deactivate";
      setError(err.message || `Unable to ${action} this service.`);
    } finally {
      setProcessingServiceId(null);
    }
  }

  function handleDeactivateService(serviceId, serviceName) {
    if (window.confirm(`Are you sure you want to deactivate "${serviceName}"?`)) {
      return changeStatus(serviceId, false);
    }
  }

  return {
    processingServiceId,
    handleDeactivateService,
    handleReactivateService: (serviceId) => changeStatus(serviceId, true),
  };
}
