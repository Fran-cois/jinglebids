const euro = new Intl.NumberFormat("en-IE", { style: "currency", currency: "EUR" });
const formatCents = cents => euro.format(cents / 100);

for (const example of document.querySelectorAll("[data-revenue-example]")) {
  const supplierView = example.dataset.revenueExample === "supplier";
  example.innerHTML = `
    <div class="revenue-assumptions">
      <p>Suppose an invoice check drops from €10 to €6 per run. The requester and supplier split the €4 saved equally. In this example, Jingle Bids takes 10% of the supplier’s €2 share.</p>
      <div class="revenue-controls">
        <label>Confirmed runs per month
          <select name="runs">
            <option>0</option><option>1</option><option>5</option><option>20</option>
            <option selected>30</option><option>100</option>
          </select>
        </label>
        <label>Forecast period
          <select name="months">
            <option value="3">3 months</option><option value="6">6 months</option>
            <option value="12" selected>12 months</option>
          </select>
        </label>
      </div>
    </div>
    <div class="revenue-breakdown">
      <table>
        <caption aria-live="polite"></caption>
        <thead><tr><th scope="col">Allocation</th><th scope="col">Per month</th><th scope="col" data-period></th></tr></thead>
        <tbody></tbody>
      </table>
      <p class="revenue-note">Assumes the same volume and savings each month. Each run requires a separate confirmed request.</p>
    </div>`;

  const rows = [
    [supplierView ? "Your supplier earnings" : "Supplier earnings", 180],
    ["Jingle Bids commission", 20],
    ["Requester savings", 200]
  ];
  const body = example.querySelector("tbody");
  const volume = example.querySelector('[name="runs"]');
  const period = example.querySelector('[name="months"]');
  const caption = example.querySelector("caption");
  const periodHeading = example.querySelector("[data-period]");
  for (const [label, cents] of rows) {
    const row = body.insertRow();
    const heading = document.createElement("th");
    heading.scope = "row";
    heading.textContent = label;
    const perRun = document.createElement("small");
    perRun.textContent = formatCents(cents) + " per run";
    heading.append(perRun);
    row.append(heading);
    row.insertCell();
    row.insertCell();
  }
  function updateProjection() {
    const runs = Number(volume.value);
    const months = Number(period.value);
    caption.textContent = `Projection for ${runs * months} confirmed runs over ${months} months`;
    periodHeading.textContent = `${months}-month total`;
    rows.forEach(([, cents], index) => {
      const monthly = cents * runs;
      body.rows[index].cells[1].textContent = formatCents(monthly);
      body.rows[index].cells[2].textContent = formatCents(monthly * months);
    });
  }
  volume.addEventListener("change", updateProjection);
  period.addEventListener("change", updateProjection);
  updateProjection();
}
