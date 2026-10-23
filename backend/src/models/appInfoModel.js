const AppInfo = {
  getInfo() {
    return {
      name: "Trackode API",
      version: "1.0.0",
      description:
        "Understand how code changes may affect your software project.",
    };
  },

  getStatus() {
    return {
      status: "ok",
      uptimeSeconds: Math.round(process.uptime()),
      timestamp: new Date().toISOString(),
    };
  },
};

module.exports = AppInfo;