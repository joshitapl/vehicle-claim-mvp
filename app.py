import json
import os
import uuid

from flask import Flask, request, jsonify, render_template, send_from_directory, redirect
from flask_cors import CORS
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address

from flask import send_file
import io
from reportlab.pdfgen import canvas

from config import Config
from models.db import execute
from services import ai_service, pricing_service, fraud_service, decision_service
from utils.security import (
    allowed_file,
    is_valid_image_signature,
    make_safe_upload_path,
    validate_claim_form,
)

app = Flask(__name__)
app.config.from_object(Config)
os.makedirs(Config.UPLOAD_FOLDER, exist_ok=True)

# Restrict CORS to same-origin by default; widen only if a separate frontend domain is used.
CORS(app, resources={r"/api/*": {"origins": "*"}})

limiter = Limiter(get_remote_address, app=app, default_limits=["200 per hour"])
# Note: the MySQL connection pool is created lazily on first query (see models/db.py),
# so the app boots even if MySQL isn't reachable yet, and unit tests don't need a live DB.

# ---------- Page routes ----------

@app.route("/")
def index():
    return redirect("/login")


@app.route("/login")
def login():
    return render_template("login.html")


@app.route("/home")
def home():
    return render_template("index.html")


@app.route("/dashboard")
def dashboard():
    return render_template("dashboard.html")

@app.route("/claim/<claim_uid>")
def claim_result_page(claim_uid):
    return render_template("claim_result.html", claim_uid=claim_uid)

@app.route("/uploads/<filename>")
def uploaded_file(filename):
    return send_from_directory(Config.UPLOAD_FOLDER, filename)


# ---------- API routes ----------

@app.route("/api/health")
def health():
    return jsonify({"status": "ok"})


@app.route("/api/pricing", methods=["GET"])
def get_pricing():
    rows = execute("SELECT part_name, severity, min_cost, max_cost FROM pricing ORDER BY part_name", fetch="all")
    return jsonify(rows)


@app.route("/api/claims", methods=["GET"])
def list_claims():
    """Claim history, newest first, with optional filtering."""
    status = request.args.get("decision")
    limit = min(int(request.args.get("limit", 50)), 200)

    query = """
        SELECT id, claim_uid, policy_number, claimant_name, vehicle_reg_number,
               total_estimated_cost, confidence_score, decision, fraud_score,
               is_flagged_fraud, status, created_at
        FROM claims
    """
    params = []
    if status:
        query += " WHERE decision = %s"
        params.append(status)
    query += " ORDER BY created_at DESC LIMIT %s"
    params.append(limit)

    rows = execute(query, tuple(params), fetch="all")
    return jsonify(rows)


@app.route("/api/claims/<claim_uid>", methods=["GET"])
def get_claim(claim_uid):
    claim = execute("SELECT * FROM claims WHERE claim_uid = %s", (claim_uid,), fetch="one")
    if not claim:
        return jsonify({"error": "Claim not found"}), 404

    parts = execute(
        "SELECT part_name, severity, description, estimated_cost, part_confidence "
        "FROM damage_parts WHERE claim_id = %s",
        (claim["id"],),
        fetch="all",
    )
    flags = execute(
        "SELECT flag_type, details, created_at FROM fraud_flags WHERE claim_id = %s",
        (claim["id"],),
        fetch="all",
    )
    claim["damaged_parts"] = parts
    claim["fraud_flags"] = flags
    return jsonify(claim)


@app.route("/api/claims/upload", methods=["POST"])
@limiter.limit("20 per hour")
def upload_claim():
    # 1. Validate form fields
    policy_number = request.form.get("policy_number", "").strip()
    claimant_name = request.form.get("claimant_name", "").strip()
    vehicle_reg_number = request.form.get("vehicle_reg_number", "").strip()

    errors = validate_claim_form(policy_number, claimant_name, vehicle_reg_number)
    if errors:
        return jsonify({"error": "Validation failed", "details": errors}), 400

    # 2. Validate file
    if "image" not in request.files:
        return jsonify({"error": "No image uploaded"}), 400
    file = request.files["image"]
    if file.filename == "" or not allowed_file(file.filename):
        return jsonify({"error": "Invalid file type. Allowed: png, jpg, jpeg, webp"}), 400
    if not is_valid_image_signature(file.stream):
        return jsonify({"error": "File content does not match a valid image"}), 400

    image_bytes = file.read()
    mime_type = file.mimetype or "image/jpeg"

    # 3. Save file safely (server-generated name, never trust client filename)
    unique_name, full_path = make_safe_upload_path(file.filename)
    with open(full_path, "wb") as f:
        f.write(image_bytes)

    claim_uid = str(uuid.uuid4())

    try:
        # 4. Fraud pre-check: duplicate + metadata (runs before/alongside AI call)
        sha256, phash = fraud_service.compute_hashes(image_bytes)
        dup_claim_id, dup_type = fraud_service.find_duplicate(sha256, phash)
        meta = fraud_service.analyze_metadata(image_bytes)

        # 5. AI damage assessment via Gemini Vision
        ai_result = ai_service.analyze_damage(image_bytes, mime_type)
        vehicle_visible = ai_result.get("vehicle_visible", True)
        damaged_parts = ai_result.get("damaged_parts", [])
        overall_confidence = float(ai_result.get("overall_confidence", 0))

        # 6. Predefined pricing lookup per part
        enriched_parts, total_cost = pricing_service.estimate_total(damaged_parts)

        # 7. Fraud scoring
        fraud_flags = list(meta["flags"])
        if dup_claim_id:
            fraud_flags.append(f"DUPLICATE_IMAGE: matches claim_id={dup_claim_id} ({dup_type})")
        fraud_score = fraud_service.compute_fraud_score(bool(dup_claim_id), meta["flags"])

        # 8. Decision recommendation
        decision = decision_service.recommend_decision(
            overall_confidence, fraud_score, total_cost, vehicle_visible
        )

        # 9. Persist everything
        claim_id = execute(
            """
            INSERT INTO claims (
                claim_uid, policy_number, claimant_name, vehicle_reg_number,
                image_path, image_hash, image_sha256, ai_raw_response,
                total_estimated_cost, confidence_score, decision,
                fraud_score, is_flagged_fraud, status
            ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
            """,
            (
                claim_uid, policy_number, claimant_name, vehicle_reg_number,
                unique_name, phash, sha256, json.dumps(ai_result),
                total_cost, overall_confidence, decision,
                fraud_score, fraud_score >= 30, "PROCESSED",
            ),
            commit=True,
        )

        for part in enriched_parts:
            execute(
                """
                INSERT INTO damage_parts (claim_id, part_name, severity, description, estimated_cost, part_confidence)
                VALUES (%s,%s,%s,%s,%s,%s)
                """,
                (
                    claim_id, part["part_name"], part["severity"],
                    part.get("description", ""), part["estimated_cost"],
                    float(part.get("confidence", 0)),
                ),
                commit=True,
            )

        execute(
            "INSERT INTO image_hashes (claim_id, phash, sha256) VALUES (%s,%s,%s)",
            (claim_id, phash, sha256),
            commit=True,
        )

        for flag_text in fraud_flags:
            flag_type = flag_text.split(":", 1)[0]
            if flag_type not in ("DUPLICATE_IMAGE", "MISSING_METADATA", "SUSPICIOUS_TIMESTAMP"):
                flag_type = "METADATA_MISMATCH"
            execute(
                "INSERT INTO fraud_flags (claim_id, flag_type, details) VALUES (%s,%s,%s)",
                (claim_id, flag_type, flag_text),
                commit=True,
            )

        return jsonify({
            "claim_uid": claim_uid,
            "decision": decision,
            "confidence_score": overall_confidence,
            "fraud_score": fraud_score,
            "total_estimated_cost": total_cost,
            "damaged_parts": enriched_parts,
            "fraud_flags": fraud_flags,
            "vehicle_visible": vehicle_visible,
            "notes": ai_result.get("notes", ""),
        }), 201

    except ai_service.AIServiceError as exc:
        execute(
            """
            INSERT INTO claims (claim_uid, policy_number, claimant_name, vehicle_reg_number,
                                 image_path, image_hash, image_sha256, status, decision)
            VALUES (%s,%s,%s,%s,%s,%s,%s,'ERROR','REVIEW')
            """,
            (claim_uid, policy_number, claimant_name, vehicle_reg_number, unique_name, "", ""),
            commit=True,
        )
        return jsonify({"error": "AI analysis failed", "details": str(exc)}), 502
    
@app.route("/download-report/<claim_uid>")
def download_report(claim_uid):

    claim = execute(
        """
        SELECT policy_number, claimant_name, vehicle_reg_number,
               total_estimated_cost, confidence_score,
               fraud_score, decision
        FROM claims
        WHERE claim_uid=%s
        """,
        (claim_uid,),
        fetch="one"
    )

    if not claim:
        return "Claim not found", 404

    parts = execute(
        """
        SELECT part_name, severity, estimated_cost
        FROM damage_parts
        WHERE claim_id = (
            SELECT id FROM claims WHERE claim_uid=%s
        )
        """,
        (claim_uid,),
        fetch="all"
    )

    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer)

    pdf.setTitle("Vehicle Claim Report")

    pdf.setFont("Helvetica-Bold", 18)
    pdf.drawString(50, 800, "INSURETECH AI")
    pdf.setFont("Helvetica", 14)
    pdf.drawString(50, 780, "Vehicle Insurance Claim Report")

    pdf.setFont("Helvetica", 12)
    pdf.drawString(50, 740, f"Policy Number: {claim['policy_number']}")
    pdf.drawString(50, 720, f"Claimant: {claim['claimant_name']}")
    pdf.drawString(50, 700, f"Vehicle: {claim['vehicle_reg_number']}")
    pdf.drawString(50, 680, f"Decision: {claim['decision']}")
    pdf.drawString(50, 660, f"Estimated Cost: ₹{claim['total_estimated_cost']}")
    pdf.drawString(50, 640, f"Fraud Score: {claim['fraud_score']}")
    pdf.drawString(50, 620, f"Confidence: {claim['confidence_score']}%")

    y = 580
    pdf.setFont("Helvetica-Bold", 14)
    pdf.drawString(50, y, "Damaged Parts")

    pdf.setFont("Helvetica", 12)
    y -= 25

    for part in parts:
        pdf.drawString(
            60,
            y,
            f"- {part['part_name']} ({part['severity']}) - ₹{part['estimated_cost']}"
        )
        y -= 20

    pdf.save()
    buffer.seek(0)

    return send_file(
        buffer,
        as_attachment=True,
        download_name=f"{claim_uid}.pdf",
        mimetype="application/pdf"
    )    


# ---------- Error handlers ----------

@app.errorhandler(413)
def too_large(e):
    return jsonify({"error": f"File too large. Max {Config.MAX_UPLOAD_MB}MB"}), 413


@app.errorhandler(429)
def rate_limited(e):
    return jsonify({"error": "Too many requests, please slow down"}), 429


if __name__ == "__main__":
    app.run(
        debug=(Config.ENV == "development"),
        host="0.0.0.0",
        port=5001
    )