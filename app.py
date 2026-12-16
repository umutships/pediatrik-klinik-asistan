from flask import Flask, render_template, request, jsonify

from Proje import academic_pediatric_agent, compute_dose_from_structured_data, initialize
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
    
    # ✅ YENİ: Doğrudan yapılandırılmış veriden hesapla (Gemini NLU yok)
    # Gemini sadece AÇIKLAMA için kullanılır; başarısız olursa Python sonucu yine döner.
        # ✅ YENİ: Doğrudan yapılandırılmış veriden hesapla (Gemini NLU yok)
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
          app.loger.exception('Sunucu hatası')
          return hata('Sunucu hatası oluştu. Lütfen tekrar deneyin.', 500)

    return jsonify(cevap)


if __name__ == "__main__":
    # Embedding modeli ağır olduğu için reloader kapalı (model iki kez yüklenmesin)
    app.run(debug=False, use_reloader=False)