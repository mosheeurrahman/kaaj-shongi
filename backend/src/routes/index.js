const express = require("express");
const { getRoot } = require("../controllers/healthController");
const healthRoutes = require("./healthRoutes");

const router = express.Router();

router.get("/", getRoot);
router.use("/api", healthRoutes);

module.exports = router;