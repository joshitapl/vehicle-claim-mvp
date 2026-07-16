// ---------- Upload page ----------
const form = document.getElementById("claimForm");
if (form) {
  const imageInput = document.getElementById("image");
  const preview = document.getElementById("preview");

  imageInput.addEventListener("change", () => {
    const file = imageInput.files[0];
    if (file) {
      preview.src = URL.createObjectURL(file);
      preview.style.display = "block";
    }
  });

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const submitBtn = document.getElementById("submitBtn");
    const statusEl = document.getElementById("status");
    submitBtn.disabled = true;
    statusEl.innerHTML = `<div class="card"><span class="spinner"></span> Analyzing image with AI, please wait…</div>`;

    const fd = new FormData();
    fd.append("policy_number", document.getElementById("policy_number").value.trim());
    fd.append("claimant_name", document.getElementById("claimant_name").value.trim());
    fd.append("vehicle_reg_number", document.getElementById("vehicle_reg_number").value.trim());
    fd.append("image", imageInput.files[0]);

    try {
      const res = await fetch("/api/claims/upload", { method: "POST", body: fd });
      const data = await res.json();
      if (!res.ok) {
        statusEl.innerHTML = `<div class="error-box">${data.error}${data.details ? ": " + JSON.stringify(data.details) : ""}</div>`;
        submitBtn.disabled = false;
        return;
      }
      window.location.href = `/claim/${data.claim_uid}`;
    } catch (err) {
      statusEl.innerHTML = `<div class="error-box">Network error: ${err.message}</div>`;
      submitBtn.disabled = false;
    }
  });
}

// ---------- Claim result page ----------
const resultContainer = document.getElementById("resultContainer");
if (resultContainer) {
  const claimUid = resultContainer.dataset.claimUid;

  (async () => {
    try {
      const res = await fetch(`/api/claims/${claimUid}`);
      const claim = await res.json();
      if (!res.ok) {
        resultContainer.innerHTML = `<div class="card error-box">${claim.error}</div>`;
        return;
      }
      renderClaim(claim);
    } catch (err) {
      resultContainer.innerHTML = `<div class="card error-box">Failed to load claim: ${err.message}</div>`;
    }
  })();

  function renderClaim(claim) {
    const partsRows = (claim.damaged_parts || []).map(p => `
      <tr>
        <td>${p.part_name}</td>
        <td>${p.severity}</td>
        <td>${p.description || "-"}</td>
        <td>$${Number(p.estimated_cost).toFixed(2)}</td>
        <td>${p.part_confidence}%</td>
      </tr>`).join("") || `<tr><td colspan="5">No damage detected</td></tr>`;

    const flagsHtml = (claim.fraud_flags || []).length
      ? claim.fraud_flags.map(f => `<div class="flag-item">⚠️ [${f.flag_type}] ${f.details}</div>`).join("")
      : `<p style="color:var(--muted)">No fraud signals detected.</p>`;

    resultContainer.innerHTML = `
      <div class="card">
        <h1>Claim Assessment Result</h1>
        <span class="badge ${claim.decision}">${claim.decision}</span>
        <div class="stat-grid">
          <div class="stat"><div class="value">$${Number(claim.total_estimated_cost).toFixed(2)}</div><div class="label">Estimated Cost</div></div>
          <div class="stat"><div class="value">${claim.confidence_score}%</div><div class="label">AI Confidence</div></div>
          <div class="stat"><div class="value">${claim.fraud_score}%</div><div class="label">Fraud Score</div></div>
          <div class="stat"><div class="value">${claim.status}</div><div class="label">Status</div></div>
        </div>
        <p><strong>Policy:</strong> ${claim.policy_number} &nbsp; | &nbsp; <strong>Claimant:</strong> ${claim.claimant_name} &nbsp; | &nbsp; <strong>Vehicle:</strong> ${claim.vehicle_reg_number}</p>
        <img src="/uploads/${claim.image_path}" style="max-width:100%;border-radius:8px;margin-top:10px;">
      </div>

      <div class="card">
        <h2>Damaged Parts</h2>
        <table>
          <thead><tr><th>Part</th><th>Severity</th><th>Description</th><th>Est. Cost</th><th>Confidence</th></tr></thead>
          <tbody>${partsRows}</tbody>
        </table>
      </div>

      <div class="card">
        <h2>Fraud Analysis</h2>
        ${flagsHtml}
      </div>
    `;
  }
}

// ---------- Dashboard page ----------
const claimsBody = document.getElementById("claimsBody");
if (claimsBody) {
  const filterSelect = document.getElementById("filterDecision");

  async function loadClaims() {
    const decision = filterSelect.value;
    const url = decision ? `/api/claims?decision=${decision}` : "/api/claims";
    const res = await fetch(url);
    const claims = await res.json();

    claimsBody.innerHTML = claims.map(c => `
      <tr style="cursor:pointer" onclick="window.location.href='/claim/${c.claim_uid}'">
        <td>${c.claim_uid.slice(0, 8)}…</td>
        <td>${c.policy_number}</td>
        <td>${c.claimant_name}</td>
        <td>${c.vehicle_reg_number}</td>
        <td>$${Number(c.total_estimated_cost).toFixed(2)}</td>
        <td>${c.confidence_score}%</td>
        <td>${c.fraud_score}%</td>
        <td><span class="badge ${c.decision}">${c.decision}</span></td>
        <td>${new Date(c.created_at).toLocaleDateString()}</td>
      </tr>`).join("") || `<tr><td colspan="9">No claims yet</td></tr>`;
  }

  filterSelect.addEventListener("change", loadClaims);
  loadClaims();
}
