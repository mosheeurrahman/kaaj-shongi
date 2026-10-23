const express = require("express");
const cors = require("cors");
const config = require("./config");
const routes = require("./routes");
const { notFound, errorHandler } = require("./middleware/errorHandler");

const app = express();

app.use(
  cors({
    origin: (origin, callback) => {
      // allow tools like curl/Postman (no origin) and whitelisted frontends
      if (!origin || config.frontendUrls.includes(origin)) {
        return callback(null, true);
      }
      return callback(new Error("Not allowed by CORS"));
    },
  })
);
app.use(express.json());

app.use("/", routes);

app.use(notFound);
app.use(errorHandler);

module.exports = app;