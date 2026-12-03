from flask import Flask, render_template, request, jsonify

from Proje import academic_pediatric_agent

app = Flask(__name__)
app.json.ensure_ascii = False

ILAC_ADLARI = {
	"paracetamol": "parasetamol",
	"ibuprofen": "ibuprofen",
	"amoxicillin": "amoksisilin",
}

ENDIKASYONLAR = {
	"cap": "toplum kökenli pnömoni",
	"aom": "akut otitis media",
}


def hata(mesaj, kod=400):
	return jsonify({"ok": False, "error": mesaj}), kod


@app.route("/")
def home():
	return render_template("index.html")


@app.route("/hesapla", methods=["POST"])
def hesapla():
	data = request.get_json(silent=True) or {}

	try:
		yas = float(data.get("yas"))
		kilo = float(data.get("kilo"))
	except (TypeError, ValueError):
		return hata("Yaş ve kilo sayısal olmalıdır.")

	yas_birimi = data.get("yas_birimi", "yil")
	ilac = str(data.get("ilac", "")).strip().lower()
	endikasyon = data.get("endikasyon")

	if yas_birimi == "ay":
		if not (0 <= yas < 216):
			return hata("Yaş 0-215 ay arasında olmalıdır.")
		yas_metni = f"{yas:g} aylık"
	else:
		if not (0 <= yas < 18):
			return hata("Yaş 0-18 yıl arasında olmalıdır.")
		yas_metni = f"{yas:g} yaşında"

	if not (0 < kilo <= 150):
		return hata("Kilo 0-150 kg arasında olmalıdır.")

	ilac_adi = ILAC_ADLARI.get(ilac, ilac)
	if not ilac_adi:
		return hata("İlaç seçiniz.")

	soru = f"{yas_metni} {kilo:g} kg çocuk için {ilac_adi} dozu nedir"
	if ilac == "amoxicillin":
		if endikasyon not in ENDIKASYONLAR:
			return hata("Amoksisilin için endikasyon seçiniz.")
		soru += f", endikasyon: {ENDIKASYONLAR[endikasyon]}"

	try:
		sonuc = academic_pediatric_agent(soru, top_k=4)
	except Exception as e:
		return hata(f"Sunucu hatası: {e}", 500)

	sonuc["query"] = soru
	return jsonify(sonuc)


@app.route("/soru", methods=["POST"])
def soru():
	data = request.get_json(silent=True) or {}
	metin = str(data.get("soru", "")).strip()

	if not metin:
		return hata("Lütfen bir soru yazınız.")
	if len(metin) > 2000:
		return hata("Soru en fazla 2000 karakter olabilir.")

	try:
		cevap = academic_pediatric_agent(metin, top_k=4)
	except Exception as e:
		return hata(f"Sunucu hatası: {e}", 500)

	return jsonify(cevap)


if __name__ == "__main__":
	# Embedding modeli ağır olduğu için reloader kapalı (model iki kez yüklenmesin)
	app.run(debug=True, use_reloader=False)