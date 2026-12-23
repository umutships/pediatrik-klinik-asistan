from flask import Flask, render_template, request, jsonify

from Proje import academic_pediatric_agent, compute_dose_from_structured_data, initialize, check_proposed_regimen
initialize()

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


@app.route('/hesapla', methods=['POST'])
def hesapla():
    data = request.get_json(silent=True) or {}
    
    try:
        yas = float(data.get('yas'))
        kilo = float(data.get('kilo'))
    except (TypeError, ValueError):
        return jsonify({'ok': False, 'error': 'Yaş ve kilo sayısal olmalıdır.'}), 400
    
    yas_birimi = data.get('yas_birimi', 'yil')
    ilac = data.get('ilac', '').strip().lower()
    endikasyon = data.get('endikasyon')
    
    # Validasyon: Yaş
    if yas_birimi == 'ay':
        if not (0 <= yas < 216):
            return jsonify({'ok': False, 'error': 'Yaş 0-215 ay arasında olmalıdır.'}), 400
    else:
        if not (0 <= yas < 18):
            return jsonify({'ok': False, 'error': 'Yaş 0-18 yıl arasında olmalıdır.'}), 400
    
    # Validasyon: Kilo
    if not (0 < kilo <= 150):
        return jsonify({'ok': False, 'error': 'Kilo 0-150 kg arasında olmalıdır.'}), 400
    
    # Gemini sadece AÇIKLAMA için kullanılır; başarısız olursa Python sonucu yine döner.
    # Doğrudan yapılandırılmış veriden hesapla (Gemini NLU yok)
    try:
        result = compute_dose_from_structured_data(
            yas=yas, kilo=kilo, yas_birimi=yas_birimi,
            ilac=ilac, endikasyon=endikasyon
        )
    except Exception:
        app.logger.exception('Sunucu hatası')
        return jsonify({'ok': False, 'error': 'Sunucu hatası oluştu. Lütfen tekrar deneyin.'}), 500

    return jsonify(result)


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
    except Exception:
        app.logger.exception('Sunucu hatası')
        return hata('Sunucu hatası oluştu. Lütfen tekrar deneyin.', 500)

    return jsonify(cevap)

@app.route('/kontrol', methods=['POST'])
def kontrol():
    """Önerilen doz rejiminin ayrı denetim rotası (check_proposed_regimen)."""
    data = request.get_json(silent=True) or {}
    try:
        drug = str(data.get('drug') or '').strip().lower()
        weight_kg = float(data.get('weight_kg'))
        age_months = float(data.get('age_months'))
        single_mg = float(data.get('single_mg'))
        doses_per_day = float(data.get('doses_per_day'))
        if not age_months.is_integer() or not doses_per_day.is_integer():
            raise ValueError
    except (TypeError, ValueError):
        return hata('İlaç, kilo, yaş (tam ay), tek doz ve günlük doz sayısı (tam sayı) zorunludur.')
    indication = str(data.get('indication') or '').strip().lower() or None
    sonuc = check_proposed_regimen(
        drug, weight_kg, int(age_months), single_mg, int(doses_per_day), indication)
    return jsonify(sonuc), 400 if sonuc.get('error') else 200


if __name__ == "__main__":
    # Embedding modeli ağır olduğu için reloader kapalı (model iki kez yüklenmesin)
    app.run(debug=False, use_reloader=False)