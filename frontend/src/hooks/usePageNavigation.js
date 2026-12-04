import { useCallback, useEffect, useState } from "react";

function readLocation() {
  return {
    pathname: window.location.pathname,
    search: window.location.search,
    state: window.history.state,
  };
}

export default function usePageNavigation() {
  const [location, setLocation] = useState(readLocation);

  useEffect(() => {
    const onPopState = () => setLocation(readLocation());
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, []);

  const navigate = useCallback((path, { replace = false, returnTo } = {}) => {
    const previous = readLocation();
    if (!replace && path === previous.pathname + previous.search) return;
    const state = {
      from: replace ? undefined : previous.pathname + previous.search,
      returnTo,
    };
    if (replace) window.history.replaceState(state, "", path);
    else window.history.pushState(state, "", path);
    setLocation(readLocation());
    window.scrollTo(0, 0);
  }, []);

  return { location, navigate };
}
