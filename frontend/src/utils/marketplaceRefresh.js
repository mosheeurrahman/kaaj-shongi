// Re-check ranking and badges on visible pages without clearing results during refresh.
export function refreshMarketplace(load) {
  let running = false;
  async function run(refreshing) {
    if (running || (refreshing && document.hidden)) return;
    running = true;
    try {
      await load(refreshing);
    } finally {
      running = false;
    }
  }
  run(false);
  const refresh = () => run(true);
  const timer = window.setInterval(refresh, 60000);
  window.addEventListener("focus", refresh);
  return () => {
    window.clearInterval(timer);
    window.removeEventListener("focus", refresh);
  };
}
