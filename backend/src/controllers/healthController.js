const AppInfo = require("../models/appInfoModel");

exports.getRoot = (req, res) => {
  res.json({
    message: "Welcome to the Trackode API 🚀",
    ...AppInfo.getInfo(),
  });
};

exports.getHealth = (req, res) => {
  res.json(AppInfo.getStatus());
};