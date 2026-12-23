const fs = require("node:fs");
const path = require("node:path");
const PDFDocument = require("pdfkit");

const margin = 48;
const bodyBottom = 746;
const ink = "#20362E";
const muted = "#61716A";
const border = "#DCE5E0";
const pale = "#DDE9E3";
const testNotice = "Stripe Sandbox test transaction. No real money transferred.";
const taka = new Intl.NumberFormat("en-BD");
const dateTime = new Intl.DateTimeFormat("en-BD", {
  timeZone: "Asia/Dhaka",
  dateStyle: "medium",
  timeStyle: "short",
});

function formatAmount(poisha) {
  const amount = BigInt(poisha);
  const whole = taka.format(amount / 100n);
  const fraction = String(amount % 100n).padStart(2, "0");
  return `BDT ${whole}.${fraction}`;
}

function renderInvoice(invoice) {
  const doc = new PDFDocument({
    size: "A4",
    margin,
    autoFirstPage: false,
    info: { Title: `Invoice ${invoice.invoice_number}`, Author: "KaajShongi" },
  });
  doc.registerFont("Invoice", path.join(__dirname, "NotoSansBengali.ttf"));
  doc.pipe(process.stdout);

  let width;
  let y;
  function write(value, x, top, options = {}) {
    doc.fillColor(options.color ?? ink).fontSize(options.size ?? 10).text(value, x, top, {
      width: options.width ?? width,
      align: options.align ?? "left",
    });
  }

  function addPage() {
    doc.addPage();
    width = doc.page.width - 2 * margin;
    doc.font("Invoice");
    doc.image(path.join(__dirname, "KaajShongi_icon.png"), margin, margin, { fit: [33, 33] });
    write("KaajShongi", margin + 42, margin + 6, { size: 17, width: 165, color: "#203D35" });
    write("INVOICE", margin + width - 220, margin, { size: 21, width: 220, align: "right", color: "#3E6A59" });
    write(invoice.invoice_number, margin + width - 220, margin + 32, { width: 220, align: "right", color: muted });

    // Keep the notice inside the margins and reserve space above it on every page.
    doc.roundedRect(margin, 764, width, 28, 5).fill(pale);
    write(testNotice, margin + 8, 772, { width: width - 16, align: "center", size: 9 });
    y = 108;
  }

  function addField(label, value) {
    if (y + 35 + doc.fontSize(10).heightOfString(value, { width }) > bodyBottom) addPage();
    write(label, margin, y, { size: 9, color: muted });
    write(value, margin, y + 16);
    y = doc.y + 10;
  }

  function tableHeader() {
    doc.roundedRect(margin, y, width, 28, 4).fill(pale);
    write("Service", margin + 8, y + 7, { width: width - 218 });
    write("Slots", margin + width - 206, y + 7, { width: 32, align: "right" });
    write("Per slot", margin + width - 167, y + 7, { width: 74, align: "right" });
    write("Amount", margin + width - 89, y + 7, { width: 81, align: "right" });
    y += 29;
  }

  addPage();
  addField("Customer", `${invoice.customer_name}\n${invoice.customer_email}`);
  addField("Service provider", invoice.provider_name);
  addField("Booking reference", invoice.booking_id);
  addField("Appointment (Dhaka time)", invoice.appointment);
  addField("Service completed (Dhaka time)", dateTime.format(new Date(invoice.completed_at)));
  addField("Invoice issued (Dhaka time)", dateTime.format(new Date(invoice.issued_at)));
  addField("Stripe payment reference", invoice.stripe_payment_intent_id);
  if (invoice.stripe_refund_id) addField("Stripe refund reference", invoice.stripe_refund_id);
  if (y + 70 > bodyBottom) addPage();
  y += 10;
  tableHeader();

  for (const item of invoice.service_items) {
    const nameWidth = width - 225;
    const rowHeight = Math.max(30, doc.fontSize(10).heightOfString(item.service_name, { width: nameWidth }) + 15);
    if (y + rowHeight > bodyBottom) {
      addPage();
      tableHeader();
    }
    write(item.service_name, margin + 8, y + 7, { width: nameWidth });
    write(String(item.quantity), margin + width - 206, y + 7, { width: 32, align: "right" });
    write(formatAmount(item.unit_price_poisha), margin + width - 167, y + 7, { width: 74, align: "right", size: 9 });
    write(formatAmount(item.total_poisha), margin + width - 89, y + 7, { width: 81, align: "right", size: 9 });
    y += rowHeight;
    doc.moveTo(margin, y).lineTo(margin + width, y).strokeColor(border).stroke();
  }

  if (y + 180 > bodyBottom) addPage();
  y += 16;
  for (const [label, amount] of [
    ["Service fee", invoice.service_fee_poisha],
    ["Platform fee", invoice.platform_fee_poisha],
    ["Tax", invoice.tax_poisha],
    ["Original payment", invoice.total_paid_poisha],
    ["Refund", invoice.refund],
    ["Net payment", invoice.net],
  ]) {
    if (label === "Net payment") doc.roundedRect(margin + width - 242, y - 3, 242, 27, 4).fill(pale);
    write(label, margin + width - 233, y + 3, { width: 104 });
    write(formatAmount(amount), margin + width - 121, y + 3, { width: 112, align: "right" });
    y += 24;
  }
  if (invoice.resolution) {
    y += 12;
    addField("Settlement", invoice.resolution.replaceAll("_", " "));
    const explanation = invoice.resolution_note.replace(/\s+/gu, " ");
    for (const paragraph of explanation.match(/.{1,500}(?: |$)|.{1,500}/gu) ?? []) {
      addField("Decision explanation", paragraph);
    }
  }
  doc.end();
}

renderInvoice(JSON.parse(fs.readFileSync(0, "utf8")));
