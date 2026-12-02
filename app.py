import os
import sys

from flask import Flask, render_template, request, jsonify

try:
	from Proje import academic_pediatric_agent, guard_api_response
except RuntimeError as exc:
	print(str(exc), file=sys.stderr)
	raise SystemExit(1) from None
from dose_safety import validate_dose_request

app = Flask(__name__)


def debug_enabled():
	return os.environ.get("FLASK_DEBUG", "").strip() == "1"


@app.route("/")
def home():
	return render_template("index.html")


@app.route("/hesapla", methods=["POST"])
def hesapla():
	data, error = validate_dose_request(request.get_json(silent=True))
	if error:
		return jsonify({"error": error}), 400

	yas = data["yas"]
	kilo = data["kilo"]
	ilac = data["ilac"]
	endikasyon = data["endikasyon"]
	drug_label = {
		"paracetamol": "parasetamol",
		"ibuprofen": "ibuprofen",
		"amoxicillin": "amoksisilin",
	}[ilac]
	indication_label = {"cap": "pnömoni (CAP)", "aom": "akut otitis media (AOM)"}.get(endikasyon)

	soru = (
		f"{yas} yaşında "
		f"{kilo} kg çocuk için "
		f"{drug_label} "
		+ (f"{indication_label} endikasyonunda " if indication_label else "")
		+ "dozu nedir"
	)

	sonuc = academic_pediatric_agent(
		soru,
		top_k=4,
		structured_dose={"drug": ilac, "indication": endikasyon},
	)

	return jsonify(guard_api_response(sonuc))


@app.route("/soru", methods=["POST"])
def soru():
	data = request.get_json(silent=True)
	if not isinstance(data, dict) or not isinstance(data.get("soru"), str) or not data["soru"].strip():
		return jsonify({"error": "Soru alanı boş olamaz."}), 400

	cevap = academic_pediatric_agent(
		data["soru"].strip(),
		top_k=4
	)

	return jsonify(guard_api_response(cevap))


if __name__ == "__main__":
	app.run(debug=debug_enabled())
