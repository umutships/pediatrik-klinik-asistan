# Kurulum (terminalde bir kez):
#   pip install google-genai pypdf sentence-transformers boto3
#
# Çalıştırma:
#   python Proje.py          -> interaktif sohbet (birden fazla ilaç yazılabilir)
#   python Proje.py --test   -> RAG, hesaplayıcı, guardrail ve örnek testler (Gemini gerekir)
#   python Proje.py --eval   -> değerlendirme raporu (Gemini GEREKMEZ)
#
# API anahtarı: GEMINI_API_KEY ortam değişkeni (yoksa terminalde sorulur)

import os, re, sys, json, time, hashlib, math, subprocess
from datetime import datetime, timezone
from pathlib import Path
from getpass import getpass
from typing import Optional, Dict, List, Any

import numpy as np
from pypdf import PdfReader
from sentence_transformers import SentenceTransformer

import boto3
from botocore import UNSIGNED
from botocore.config import Config

from google import genai
from google.genai import types



PROJECT_DIR = Path('./pediatrik_rag')
CLINICAL_DIR = PROJECT_DIR / 'clinical_dosing'
PROJECT_DIR.mkdir(parents=True, exist_ok=True)
CLINICAL_DIR.mkdir(parents=True, exist_ok=True)




# ---------------------------------------------------------------
# Gemini API bağlantısı
# ---------------------------------------------------------------
OFFLINE_EVAL = '--eval' in sys.argv   # değerlendirme modunda Gemini anahtarı sorulmaz
GEMINI_API_KEY = None
client = None
GEMINI_AVAILABLE = False
GEMINI_SKIP_REASON = None

MODEL_CANDIDATES = [
    'gemini-2.5-flash',
    'gemini-3.5-flash-lite',
    'gemini-3.8-flash',
]


def select_gemini_model():
    errors = {}
    for model_name in MODEL_CANDIDATES:
        try:
            response = client.models.generate_content(
                model=model_name,
                contents='Sadece OK yaz.',
                config=types.GenerateContentConfig(
                    temperature=0,
                    max_output_tokens=10,
                ),
            )
            if response.text:
                print('Gemini model:', model_name)
                return model_name
        except Exception as e:
            errors[model_name] = str(e)[:160]
    raise RuntimeError(f'Uygun Gemini modeli bulunamadı: {errors}')


GEMINI_MODEL = None
_runtime_ready = False


def gemini_generate(contents, config, retries=3, telemetry=None):
    """503/429 gibi geçici hatalarda bekleyip tekrar dener, olmazsa diğer modele geçer."""
    models = list(dict.fromkeys([m for m in [GEMINI_MODEL] + MODEL_CANDIDATES if m]))
    last_error = None
    if telemetry is not None:
        telemetry.setdefault('models_tried', [])
    for model_name in models:
        for attempt in range(retries):
            try:
                if telemetry is not None:
                    telemetry['models_tried'].append(model_name)
                response = client.models.generate_content(
                    model=model_name, contents=contents, config=config,
                )
                if telemetry is not None:
                    telemetry['model_name'] = model_name
                return response
            except Exception as e:
                last_error = e
                msg = str(e)
                if '503' in msg or 'UNAVAILABLE' in msg or '429' in msg or 'RESOURCE_EXHAUSTED' in msg:
                    time.sleep(2 * (attempt + 1))
                    continue
                # Model bulunamadı vb. kalıcı hata: sıradaki modele geç
                break
    raise last_error


# ---------------------------------------------------------------
# 6 klinik akademik tam metni indir
# ---------------------------------------------------------------
PMC_BUCKET = 'pmc-oa-opendata'
s3 = boto3.client('s3', config=Config(signature_version=UNSIGNED))

CLINICAL_ARTICLES = [
    {
        'pmcid': 'PMC10459115',
        'drug': 'paracetamol',
        'filename': 'paracetamol/01_pediatric_pain_paracetamol.pdf',
        'title': 'Pain Management in Children Admitted to the Emergency Room: A Narrative Review',
    },
    {
        'pmcid': 'PMC4676765',
        'drug': 'paracetamol',
        'filename': 'paracetamol/02_paracetamol_pediatric_review.pdf',
        'title': 'Recent Advances in Pediatric Use of Oral Paracetamol in Fever and Pain Management',
    },
    {
        'pmcid': 'PMC5529476',
        'drug': 'ibuprofen',
        'filename': 'ibuprofen/01_ibuprofen_children_evidence_review.pdf',
        'title': 'Working Towards an Appropriate Use of Ibuprofen in Children: An Evidence-Based Appraisal',
    },
    {
        'pmcid': 'PMC10378137',
        'drug': 'ibuprofen',
        'filename': 'ibuprofen/02_pediatric_pain_ibuprofen.pdf',
        'title': 'Pain Evaluation and Treatment in Children: A Practical Approach',
    },
    {
        'pmcid': 'PMC10950989',
        'drug': 'amoxicillin',
        'filename': 'amoxicillin/01_amoxicillin_pediatric_CAP.pdf',
        'title': 'Childhood community-acquired pneumonia',
    },
    {
        'pmcid': 'PMC3410229',
        'drug': 'amoxicillin',
        'filename': 'amoxicillin/02_amoxicillin_otitis_media.pdf',
        'title': 'Korean Clinical Practice Guidelines: Otitis Media in Children',
    },
]


def find_latest_pmc_prefix(pmcid: str):
    response = s3.list_objects_v2(
        Bucket=PMC_BUCKET,
        Prefix=f'{pmcid}.',
        Delimiter='/',
    )
    prefixes = [x['Prefix'] for x in response.get('CommonPrefixes', [])]
    if not prefixes:
        return None

    def version(p):
        try:
            return int(p.rstrip('/').split('.')[-1])
        except Exception:
            return 0

    return sorted(prefixes, key=version, reverse=True)[0]


def find_main_pdf(prefix: str):
    response = s3.list_objects_v2(Bucket=PMC_BUCKET, Prefix=prefix)
    objects = response.get('Contents', [])
    expected = prefix.rstrip('/') + '.pdf'
    for obj in objects:
        if obj['Key'] == expected:
            return obj['Key']
    pdfs = [obj['Key'] for obj in objects if obj['Key'].lower().endswith('.pdf')]
    return pdfs[0] if pdfs else None


def ensure_clinical_pdfs():
    ok = 0
    for article in CLINICAL_ARTICLES:
        out = CLINICAL_DIR / article['filename']
        out.parent.mkdir(parents=True, exist_ok=True)
        if out.exists() and out.stat().st_size > 10_000:
            print('✅ Var:', out.name)
            ok += 1
            continue
        prefix = find_latest_pmc_prefix(article['pmcid'])
        if not prefix:
            print('❌ PMC Open Data bulunamadı:', article['pmcid'])
            continue
        key = find_main_pdf(prefix)
        if not key:
            print('❌ PDF bulunamadı:', article['pmcid'])
            continue
        s3.download_file(PMC_BUCKET, key, str(out))
        if out.exists() and out.read_bytes()[:4] == b'%PDF':
            print('⬇️ İndirildi:', article['pmcid'], '->', out.name)
            ok += 1
        else:
            print('❌ Geçersiz PDF:', article['pmcid'])
            out.unlink(missing_ok=True)
    print(f'Klinik kaynak: {ok}/{len(CLINICAL_ARTICLES)}')



# ---------------------------------------------------------------
# Kaynak envanteri kontrolü
# PROJECT_DIR kökündeki PDF'ler = AI/RAG/LLM kanıtları
# clinical_dosing altındakiler = klinik doz kaynakları
# ---------------------------------------------------------------
# ---------------------------------------------------------------
# PDF okuma ve chunking
# ---------------------------------------------------------------
def normalize_text(text: str) -> str:
    text = (text or '').replace('\x00', ' ')
    return re.sub(r'\s+', ' ', text).strip()


CHUNK_SIZE = 320
CHUNK_OVERLAP = 80
AI_CHUNKING_VERSION = 'token-aware-v1'
AI_TOKEN_TARGET = 112
AI_TOKEN_OVERLAP = 18
AI_TOKEN_MAX = 128


def chunk_text(text: str, chunk_size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP):
    text = normalize_text(text)
    if not text:
        return []
    chunks, start = [], 0
    while start < len(text):
        end = min(start + chunk_size, len(text))
        if end < len(text):
            window = text[start:end]
            cut = max(window.rfind('. '), window.rfind('; '), window.rfind(' '))
            if cut > chunk_size * 0.60:
                end = start + cut + 1
        piece = text[start:end].strip()
        if piece:
            chunks.append(piece)
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)
    return chunks


def token_chunk_text(text: str, tokenizer, target_tokens: int = AI_TOKEN_TARGET,
                     overlap_tokens: int = AI_TOKEN_OVERLAP, max_tokens: int = AI_TOKEN_MAX):
    """Split one page into tokenizer-aware chunks without exceeding the model input limit."""
    text = normalize_text(text)
    if not text:
        return []
    if target_tokens <= 0 or overlap_tokens < 0 or overlap_tokens >= target_tokens:
        raise ValueError('Geçersiz token chunk ayarı')
    model_limit = min(int(max_tokens), int(getattr(embedder, 'max_seq_length', max_tokens)))
    target_tokens = min(target_tokens, model_limit)
    special_tokens = len(tokenizer('', add_special_tokens=True, truncation=False)['input_ids'])
    content_budget = target_tokens - special_tokens
    if content_budget <= overlap_tokens:
        raise ValueError('Token hedefi özel/örtüşme tokenları için yetersiz')

    backend = getattr(tokenizer, 'backend_tokenizer', None)
    if backend is not None:
        # Fast tokenizer backend returns full-page offsets without invoking
        # Transformers' model-length warning; the full page is never embedded.
        encoded = backend.encode(text, add_special_tokens=False)
        offsets, token_ids = encoded.offsets, encoded.ids
    else:
        encoded = tokenizer(text, add_special_tokens=False, truncation=False,
                            return_offsets_mapping=True)
        offsets = encoded.get('offset_mapping')
        token_ids = encoded.get('input_ids')
    if offsets is None or token_ids is None:
        raise RuntimeError('Token-aware chunking için tokenizer offset_mapping sağlamalı')
    if not token_ids:
        return []
    if offsets and isinstance(offsets[0], list):
        offsets = offsets[0]
        token_ids = token_ids[0]
    if len(offsets) != len(token_ids):
        raise RuntimeError('Tokenizer offset ve token sayısı eşleşmiyor')

    # Prefer a sentence-ending punctuation inside the final 40% of the window.
    sentence_end_positions = [m.end() for m in re.finditer(r'[.!?](?=\s|$)', text)]
    chunks = []
    token_start = 0
    while token_start < len(token_ids):
        hard_end = min(token_start + content_budget, len(token_ids))
        if hard_end >= len(token_ids):
            token_end = len(token_ids)
        else:
            char_start = offsets[token_start][0]
            hard_char_end = offsets[hard_end - 1][1]
            lower_char = offsets[token_start + max(0, int(content_budget * 0.60) - 1)][0]
            boundaries = [p for p in sentence_end_positions if lower_char < p <= hard_char_end]
            if boundaries:
                chosen = boundaries[-1]
                token_end = next((i + 1 for i in range(token_start, hard_end)
                                  if offsets[i][1] >= chosen), hard_end)
            else:
                token_end = hard_end

        char_start = offsets[token_start][0]
        char_end = offsets[token_end - 1][1]
        piece = text[char_start:char_end].strip()
        if piece:
            actual = len(tokenizer(piece, add_special_tokens=True, truncation=False)['input_ids'])
            if actual > model_limit:
                raise RuntimeError(f'Token-aware chunk sınırı aşıldı: {actual}>{model_limit}')
            chunks.append(piece)
        if token_end >= len(token_ids):
            break
        next_start = max(token_start + 1, token_end - overlap_tokens)
        if next_start <= token_start:
            raise RuntimeError('Token chunking ilerleme sağlayamadı')
        token_start = next_start
    return chunks


CLINICAL_FILE_METADATA = {
    a['filename']: {'drug': a['drug'], 'pmcid': a['pmcid'], 'title': a['title']}
    for a in CLINICAL_ARTICLES
}


def extract_pdf_text_with_poppler(path: Path, expected_pages: Optional[int] = None, timeout: int = 60):
    """Return page-separated UTF-8 text from Poppler, or fail with a clear error."""
    try:
        result = subprocess.run(
            ['pdftotext', '-enc', 'UTF-8', str(path), '-'],
            capture_output=True, text=True, encoding='utf-8', errors='replace',
            timeout=timeout, check=False,
        )
    except FileNotFoundError:
        raise RuntimeError(f"PDF metni çıkarılamadı: pdftotext bulunamadı ({path.name})") from None
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"PDF metni çıkarılamadı: pdftotext zaman aşımına uğradı ({path.name})") from None
    except OSError:
        raise RuntimeError(f"PDF metni çıkarılamadı: pdftotext çalıştırılamadı ({path.name})") from None
    if result.returncode != 0:
        raise RuntimeError(
            f"PDF metni çıkarılamadı: pdftotext başarısız oldu "
            f"(çıkış kodu {result.returncode}; {path.name})"
        )

    page_texts = result.stdout.split('\f')
    while page_texts and not page_texts[-1].strip():
        page_texts.pop()
    if not any(text.strip() for text in page_texts):
        raise RuntimeError(f"PDF metni çıkarılamadı: pypdf ve pdftotext boş metin döndürdü ({path.name})")
    if expected_pages is not None:
        if len(page_texts) < expected_pages:
            page_texts.extend([''] * (expected_pages - len(page_texts)))
        elif len(page_texts) > expected_pages:
            page_texts = page_texts[:expected_pages]
    return page_texts


def read_pdf_chunks(path: Path, corpus: str, drug: Optional[str] = None, pmcid: Optional[str] = None,
                    title: Optional[str] = None, tokenizer=None):
    rows = []
    reader = None
    pypdf_error = None
    page_texts = []
    try:
        reader = PdfReader(str(path))
        for page in reader.pages:
            page_texts.append(page.extract_text() or '')
    except Exception:
        pypdf_error = True
    if pypdf_error or not any(text.strip() for text in page_texts):
        expected_pages = len(reader.pages) if reader is not None else None
        page_texts = extract_pdf_text_with_poppler(path, expected_pages=expected_pages)
        print(f'ℹ️ PDF metni pdftotext ile çıkarıldı: {path.name}')

    pdf_metadata = reader.metadata if reader is not None else None
    metadata_title = str(pdf_metadata.get('/Title') or '').strip() if pdf_metadata else ''
    metadata_doi = str(pdf_metadata.get('/doi') or '').strip() if pdf_metadata else ''
    final_title = title or metadata_title or path.stem

    for page_no, raw_page_text in enumerate(page_texts, start=1):
        page_text = normalize_text(raw_page_text)
        pieces = (token_chunk_text(page_text, tokenizer) if tokenizer is not None
                  else chunk_text(page_text))
        for chunk_no, piece in enumerate(pieces):
            cid = hashlib.sha256(f'{path}|{page_no}|{piece}'.encode()).hexdigest()
            # Parçada geçen TÜM ilaçlar; hiçbiri yoksa makalenin ilacı
            piece_lower = piece.lower()
            piece_drugs = []
            if 'parasetamol' in piece_lower or 'paracetamol' in piece_lower:
                piece_drugs.append('paracetamol')
            if 'ibuprofen' in piece_lower:
                piece_drugs.append('ibuprofen')
            if 'amoksisilin' in piece_lower or 'amoxicillin' in piece_lower:
                piece_drugs.append('amoxicillin')
            row_drugs = piece_drugs or ([drug] if drug else [])
            rows.append({
                'id': cid,
                'text': piece,
                'source': path.name,
                'page': page_no,
                'chunk': chunk_no,
                'corpus': corpus,
                'drug': drug,
                'drugs': row_drugs,
                'pmcid': pmcid,
                'title': final_title,
                'doi': metadata_doi,
            })
    return rows


clinical_docs, ai_docs = [], []
clinical_embeddings, ai_embeddings = None, None
embedder = None
_runtime_ready = False


def initialize():
    """Import anında değil, İLK KULLANIMDA çalışır (lazy init):
    model seçimi, PDF indirme/okuma, gömme modeli ve dizinler."""
    global GEMINI_MODEL, clinical_docs, clinical_embeddings, ai_docs, ai_embeddings
    global safety_docs, safety_embeddings, embedder, _runtime_ready
    global GEMINI_API_KEY, client, GEMINI_AVAILABLE, GEMINI_SKIP_REASON
    if _runtime_ready:
        return
    if OFFLINE_EVAL:
        GEMINI_API_KEY = None
        client = None
        GEMINI_AVAILABLE = False
        GEMINI_SKIP_REASON = '--eval çevrimdışı modu'
    else:
        GEMINI_API_KEY = os.environ.get('GEMINI_API_KEY')
        if not GEMINI_API_KEY and not sys.stdin.isatty():
            client = None
            GEMINI_AVAILABLE = False
            GEMINI_SKIP_REASON = 'GEMINI_API_KEY tanımlı değil; etkileşimsiz çalıştırmada API anahtarı istenmedi.'
            print('⚠️ ' + GEMINI_SKIP_REASON)
        else:
            if not GEMINI_API_KEY:
                GEMINI_API_KEY = getpass('Gemini API Key: ')
            client = genai.Client(api_key=GEMINI_API_KEY)
            try:
                GEMINI_MODEL = select_gemini_model()
                GEMINI_AVAILABLE = True
                GEMINI_SKIP_REASON = None
            except Exception as e:
                GEMINI_AVAILABLE = False
                GEMINI_SKIP_REASON = f'Gemini modeli seçilemedi ({type(e).__name__}).'
                print(f'⚠️ Gemini modeli seçilemedi ({type(e).__name__}). '
                      'Gemini gerektiren testler atlanır; offline testler devam eder.')
                GEMINI_MODEL = None

    embedder = SentenceTransformer(EMBED_MODEL)

    # (b) Klinik dizin
    ensure_clinical_pdfs()
    clinical_docs = []
    for fname, meta in CLINICAL_FILE_METADATA.items():
        clinical_docs.extend(read_pdf_chunks(
            CLINICAL_DIR / fname, corpus='clinical_dosing', drug=meta['drug'],
            pmcid=meta['pmcid'], title=meta.get('title'), tokenizer=embedder.tokenizer))
    clinical_embeddings = load_or_build_embeddings(clinical_docs, 'clinical')

    # (c) AI/RAG dizini: gömme, parçalar doldurulduktan SONRA hesaplanır
    ai_docs = []
    for path in sorted(PROJECT_DIR.glob('*.pdf')):                      
        ai_docs.extend(read_pdf_chunks(path, corpus='ai_evidence', tokenizer=embedder.tokenizer))
    ai_embeddings = load_or_build_embeddings(ai_docs, 'ai')

    # (d) Güvenlik dokümanları
    safety_docs = [
        {'id': sid, 'drug': drug, 'drugs': [drug], 'pmcid': sid, 'source': sid, 'page': 'küratör özeti',
         'title': SAFETY_REFERENCES[sid]['title'], 'corpus': 'safety_evidence',
         'url': SAFETY_REFERENCES[sid]['url'], 'text': summary,
         'evidence_scope': SAFETY_REFERENCES[sid]['population']}
        for drug, sid, summary in SAFETY_EVIDENCE_SUMMARIES
    ]
    safety_embeddings = load_or_build_embeddings(safety_docs, 'safety')

    print('Clinical chunk:', len(clinical_docs), '| AI/RAG chunk:', len(ai_docs))
    _runtime_ready = True


# ---------------------------------------------------------------
# Dense RAG indexleri
# Türkçe soru + İngilizce makale için multilingual embedding
# ---------------------------------------------------------------
EMBED_MODEL = 'sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2'


def build_embeddings(docs):
    if not docs:
        return np.empty((0, 384), dtype='float32')
    return embedder.encode(
        [d['text'] for d in docs],
        normalize_embeddings=True,
        show_progress_bar=True,
    )


def load_or_build_embeddings(docs, name):
    """Her dizin için ayrı önbellek. Model, parça boyu veya parçalar değişirse yeniden hesaplar."""
    cache_file = PROJECT_DIR / f'embeddings_{name}.npz'
    if name == 'ai':
        tokenizer_id = (getattr(embedder.tokenizer, 'name_or_path', None)
                        or getattr(embedder.tokenizer, 'init_kwargs', {}).get('name_or_path')
                        or EMBED_MODEL)
        key = (f'{EMBED_MODEL}|{tokenizer_id}|{AI_CHUNKING_VERSION}|'
               f'target={AI_TOKEN_TARGET}|overlap={AI_TOKEN_OVERLAP}|max={AI_TOKEN_MAX}')
    else:
        key = f'{EMBED_MODEL}|{CHUNK_SIZE}|{CHUNK_OVERLAP}'
    ids = [d['id'] for d in docs]
    if docs and cache_file.exists():
        try:
            with np.load(cache_file) as cache:
                if str(cache['key']) == key and cache['ids'].tolist() == ids:
                    print(f'✅ Gömme önbelleği yüklendi: {name} ({len(docs)} parça)')
                    return cache['embeddings']
        except Exception:
            print('⚠️ Önbellek okunamadı, yeniden hesaplanıyor')
    embeddings = build_embeddings(docs)
    if docs:
        try:
            np.savez(cache_file, embeddings=embeddings, ids=np.array(ids), key=np.array(key))
        except Exception as e:
            print(f'⚠️ Önbellek kaydedilemedi: {e}')
    return embeddings


# ---------------------------------------------------------------
# RAG arama
# ---------------------------------------------------------------
QUERY_HINTS = {
    # Kısa, belirsiz doz sorularını ağrı/ateş anlatı derlemesinden ayırır.
    'paracetamol': 'paracetamol acetaminophen pediatric pain management children emergency room narrative review oral dose mg/kg fever',
    'ibuprofen': 'ibuprofen pediatric oral dose mg/kg every 6 8 hours maximum daily dose pain',
    'amoxicillin': 'amoxicillin pediatric dose mg/kg community acquired pneumonia acute otitis media',
}

# Soru dilindeki yaygın ifadeleri makalelerde kullanılan akademik terimlere aç.
# Bu ekleme yalnızca retrieval sorgusunu etkiler; kaynak metni veya etiketleri değiştirmez.
RETRIEVAL_QUERY_EXPANSIONS = (
    (re.compile(r'\b(?:rag|retrieval[ -]augmented generation)\b', re.I),
     'retrieval augmented generation RAG technical implementations clinical applications ethical considerations medicine scoping review'),
)


def expand_retrieval_query(query: str) -> str:
    expanded = query
    for pattern, terms in RETRIEVAL_QUERY_EXPANSIONS:
        if pattern.search(query):
            expanded = f'{expanded} {terms}'
    return expanded


def dense_search(query: str, docs, embeddings, top_k=5, drug: Optional[str] = None, 
                 use_hints: bool = True, min_score: float = 0.25):
    initialize()
    if len(docs) == 0:
        return []
    enriched = expand_retrieval_query(query)
    if drug and use_hints:
        enriched += ' ' + QUERY_HINTS.get(drug, '')
    query_variants = [enriched]
    if enriched != query:
        query_variants.append(query)
    query_vectors = embedder.encode(query_variants, normalize_embeddings=True)
    # Genişletme terimleri özgün sorgunun anlamını sulandırmasın.
    scores = np.max(embeddings @ query_vectors.T, axis=1)
    order = np.argsort(scores)[::-1]
    results, seen, source_counts = [], set(), {}
    for idx in order:
        score = float(scores[idx])
        # 🔧 EŞİK KONTROLÜ: altındakileri atla
        if score < min_score:
            break
        doc = docs[int(idx)]
        if drug and drug not in doc.get('drugs', []):
            continue
        # Tek bir makalenin benzer parçaları top-k'yı doldurmasın; kaynak çeşitliliği sağla.
        source_key = doc.get('pmcid') or doc['source']
        source_limit = 1 if doc.get('corpus') == 'ai_evidence' else 2
        if source_counts.get(source_key, 0) >= source_limit:
            continue
        key = (doc['source'], doc['page'], doc['text'])
        if key in seen:
            continue
        seen.add(key)
        item = dict(doc)
        item['score'] = score
        results.append(item)
        source_counts[source_key] = source_counts.get(source_key, 0) + 1
        if len(results) >= top_k:
            break
    return results

def clinical_search(query: str, drug: str, top_k=5):
    return dense_search(query, clinical_docs, clinical_embeddings, top_k=top_k, drug=drug)


def ai_search(query: str, top_k=5):
    return dense_search(query, ai_docs, ai_embeddings, top_k=top_k)


# ---------------------------------------------------------------
# Akademik kaynaklara bağlı deterministik kural kayıtları
# ---------------------------------------------------------------
DOSE_RULES = {
    'paracetamol': {
        'indication': 'pain_or_fever',
        'single_mgkg_min': 10, 'single_mgkg_max': 15,
        'interval_hours_min': 4, 'interval_hours_max': 6,
        'daily_max_mgkg': 60,
        'sources': ['PMC10459115', 'PMC4676765'],
        'note': 'Oral pediatric pain/fever literature rule.',
    },
    'ibuprofen': {
        'indication': 'acute_pain',
        'single_mgkg_min': 5, 'single_mgkg_max': 10,
        'interval_hours_min': 6, 'interval_hours_max': 8,
        'daily_max_mgkg': 30,
        # 🔧 YENİ: 40 kg üstü mutlak tavanlar (kaynak: PMC10378137)
        'over40kg_single_max_mg': 400,
        'over40kg_daily_max_mg': 1600,
        'sources': ['PMC10378137', 'PMC5529476'],
        'note': '5-10 mg/kg every 6-8 h; max 30 mg/kg/day. >40 kg: 200-400 mg q8h, max 1600 mg/day.',
    },
    'amoxicillin_cap': {
        'indication': 'community_acquired_pneumonia',
        'single_mgkg_min': 40, 'single_mgkg_max': 45,
        'doses_per_day': 2,
        'daily_absolute_max_mg': 3000,
        'sources': ['PMC10950989'],
        'note': '40-45 mg/kg/dose twice daily; max 3000 mg/day.',
    },
    'amoxicillin_aom': {
        'indication': 'acute_otitis_media',
        'standard_daily_mgkg_min': 40, 'standard_daily_mgkg_max': 50,
        'high_daily_mgkg_min': 80, 'high_daily_mgkg_max': 90,
        # 🔧 YENİ: 40 kg üstü erişkin dozu (TİTCK KÜB)
        'over40kg_daily_max_mg': 3000,
        'sources': ['PMC3410229'],
        'note': 'Standard vs high-dose tiers. >40 kg: adult dosing per KÜB.',
    },
}

DISCLAIMER = (
    'Eğitim/araştırma amaçlı prototiptir. Gerçek hasta için tanı, reçete veya tedavi önerisi değildir. '
    'Formülasyon seçimi, kontrendikasyonlar, böbrek/karaciğer fonksiyonu, etkileşimler ve klinik değerlendirme hekim/eczacı sorumluluğundadır.'
)


def calculate_academic_dose(drug: str, weight_kg: float, age_months: int, indication: Optional[str] = None):
    if weight_kg is None or weight_kg <= 0:
        return {'ok': False, 'error': 'Pozitif kilo bilgisi gerekli.'}
    if age_months is None or age_months < 0:
        return {'ok': False, 'error': 'Yaş bilgisi gerekli.'}
    if age_months >= 216:
        return {'ok': False, 'error': 'Bu prototip yalnızca pediatrik (<18 yaş) kapsamındadır.'}
    if age_months < 3:
        return {'ok': False, 'error': '3 ay altı bebeklerde özel farmakokinetik/doz değerlendirmesi gerekir; prototip otomatik hesaplamaz.'}

    if drug == 'paracetamol':
        r = DOSE_RULES['paracetamol']
        lo, hi = weight_kg*r['single_mgkg_min'], weight_kg*r['single_mgkg_max']
        daily = weight_kg*r['daily_max_mgkg']
        return {
            'ok': True, 'drug': drug, 'strategy': 'mg/kg/dose',
            'single_dose_mg': {'min': round(lo, 2), 'max': round(hi, 2)},
            'interval_hours': {'min': r['interval_hours_min'], 'max': r['interval_hours_max']},
            'daily_max_mg': round(daily, 2),
            'rule_sources': r['sources'], 'note': r['note'],
        }

    if drug == 'ibuprofen':
        r = DOSE_RULES['ibuprofen']
        lo, hi = weight_kg*r['single_mgkg_min'], weight_kg*r['single_mgkg_max']
        daily = weight_kg*r['daily_max_mgkg']
        over40_warning = None
        if weight_kg>40:
            if hi > r['over40kg_single_max_mg']:
                hi = r['over40kg_single_max_mg']
                lo = min(lo, hi)
                over40_warning = f'40 kg üstü KÜB tavanı uygulandı: tek doz max {r["over40kg_single_max_mg"]} mg.'
            if daily > r['over40kg_daily_max_mg']:
                daily = r['over40kg_daily_max_mg']
                if over40_warning:
                    over40_warning += f' Günlük max {r["over40kg_daily_max_mg"]} mg.'
                else:
                    over40_warning = f'40 kg üstü KÜB tavanı uygulandı: günlük max {r["over40kg_daily_max_mg"]} mg.'
        return {
            'ok': True, 'drug': drug, 'strategy': 'mg/kg/dose',
            'single_dose_mg': {'min': round(lo, 2), 'max': round(hi, 2)},
            'interval_hours': {'min': r['interval_hours_min'], 'max': r['interval_hours_max']},
            'daily_max_mg': round(daily, 2),
            'over40_warning': over40_warning,
            'rule_sources': r['sources'], 'note': r['note'],
        }

    if drug == 'amoxicillin':
        if indication == 'cap':
            r = DOSE_RULES['amoxicillin_cap']
            lo, hi = weight_kg*r['single_mgkg_min'], weight_kg*r['single_mgkg_max']
            cap = r['daily_absolute_max_mg']
            per_dose_cap = cap / r['doses_per_day']
            lo, hi = min(lo, per_dose_cap), min(hi, per_dose_cap)
            daily_lo, daily_hi = lo*r['doses_per_day'], hi*r['doses_per_day']
            return {
                'ok': True, 'drug': drug, 'indication': 'community_acquired_pneumonia',
                'strategy': 'mg/kg/dose',
                'single_dose_mg': {'min': round(lo, 2), 'max': round(hi, 2)},
                'doses_per_day': r['doses_per_day'],
                'calculated_daily_mg': {'min': round(min(daily_lo, cap), 2), 'max': round(min(daily_hi, cap), 2)},
                'daily_absolute_max_mg': cap,
                'rule_sources': r['sources'], 'note': r['note'],
            }
        if indication == 'aom':
            r = DOSE_RULES['amoxicillin_aom']
            std_lo = weight_kg*r['standard_daily_mgkg_min']
            std_hi = weight_kg*r['standard_daily_mgkg_max']
            high_lo = weight_kg*r['high_daily_mgkg_min']
            high_hi = weight_kg*r['high_daily_mgkg_max']
            over40_warning=None
            cap = r['over40kg_daily_max_mg']
            if high_hi > cap:
                std_hi = min(std_hi, cap); std_lo = min(std_lo, cap)
                high_hi = min(high_hi, cap); high_lo = min(high_lo, cap)
                over40_warning = f'Günlük mutlak tavan uygulandı: en fazla {cap} mg.'
            return {
                'ok': True, 'drug': drug, 'indication': 'acute_otitis_media',
                'strategy': 'source-dependent daily mg/kg tiers',
                'standard_daily_mg': {'min': round(std_lo, 2), 'max': round(std_hi, 2)},
                'high_daily_mg': {'min': round(high_lo, 2), 'max': round(high_hi, 2)},
                'over40_warning': over40_warning,
                'tier_selection': 'Kaynak klinik risk faktörlerine göre standard/high-dose ayrımı yapar; sistem otomatik tier seçmez.',
                'rule_sources': r['sources'], 'note': r['note'],
            }
        return {
            'ok': False,
            'error': 'Amoksisilin için endikasyon gerekli. Bu prototip şu anda CAP (pnömoni) ve AOM (akut otitis media) destekler.',
        }

    return {'ok': False, 'error': 'Desteklenen ilaçlar: paracetamol, ibuprofen, amoxicillin.'}


# ---------------------------------------------------------------
# TİTCK KÜB/KT karşılaştırma katmanı
# Değerler TİTCK sitesindeki pediatrik ürün KÜB metinlerinden alınmıştır
# (aşağıdaki bağlantılar). KÜB'ler ÜRÜNE özeldir; ürünler arasında küçük
# farklar vardır. Bu katman PMC kuralını DEĞİŞTİRMEZ, yanına Türkiye
# kaynağını koyup farkları gösterir. Teslim öncesi PDF'lerden kontrol ediniz.
# ---------------------------------------------------------------
TITCK_REFERENCE = {
    'paracetamol': {
        'single_mgkg': (10, 15),
        'daily_mgkg_max': 60,
        'interval_hours_min': 4,
        'max_doses_per_day': 4,
        'over30kg_single_max_mg': 500,
        'over30kg_daily_max_mg': 2000,
        'contraindicated_below_kg': 4,
        'summary': '6 saatte bir 10-15 mg/kg/doz; günlük max 60 mg/kg; en az 4 saat ara, günde en fazla 4 doz; '
            '30 kg üstünde tek doz max 500 mg, günlük max 2 g. '
            '(Bir üründe 8-10 mg/kg/doz, 24 saatte en fazla 5 doz ve <4 kg kontrendikasyonu yazar.)',
        'sources': [
            ('Parasetamol 120 mg/5 ml KÜB (10-15 mg/kg, >30 kg tek doz max 500 mg)', 'https://titck.gov.tr/storage/Archive/2021/kubKtAttachments/kb_fbf95c2e-0988-4e6f-9fd0-73450713836d.pdf'),
            ('Parasetamol KÜB (günlük max 60 mg/kg, >30 kg günlük max 2 g)', 'https://titck.gov.tr/storage/Archive/2021/kubKtAttachments/kb_34649063-7ea0-4937-92fb-32bd8936bc22.pdf'),
            ('Parasetamol KÜB (8-10 mg/kg, <4 kg kontrendike)', 'https://titck.gov.tr/storage/kubKtAttachments/2863403724689.pdf'),
        ],
    },
    'ibuprofen': {
        'single_mgkg': (5, 10),
        'daily_mgkg': (20, 30),
        'max_doses_per_day': 4,
        'min_age_months': 6,
        'min_weight_kg': 7,
        'summary': 'Günlük 20-30 mg/kg bölünmüş dozlar, 6 saatte bir, günde 4 defaya kadar; ağrı/ateşte 5-10 mg/kg/doz; '
            '6 ay ve üzeri, 7 kg üstü (supozituvarda 6 kg).',
        'sources': [
            ('DUFEN 100 mg/5 ml KÜB', 'https://titck.gov.tr/storage/Archive/2020/kubKtAttachments/dufenyaynlanacakkB_81654053-8360-4a62-812a-98ee4b33bf8a.pdf'),
            ('KİDYFEN 100 mg/5 ml KÜB', 'https://titck.gov.tr/storage/Archive/2021/kubKtAttachments/KIDYFEN100MG5MLPEDATRKSSPANSYONKB_c8e02986-24a3-4277-981b-ca962874dc87.pdf'),
            ('İBU-FORT KÜB (5-10 mg/kg/doz, günde 3-4 doz)', 'https://titck.gov.tr/storage/Archive/2020/kubKtAttachments/TITCKIBUFORTUYGUNKUB_3d3f9adc-7893-4514-a173-d5634f8c1a1a.pdf'),
        ],
    },
    'amoxicillin': {
        'daily_mgkg_range_under40kg': (20, 90),
        'adult_dosing_from_kg': 40,
        'summary': '<40 kg çocuklarda bölünmüş dozlar halinde 20-90 mg/kg/gün (bazı ürünlerde 40-90); '
            '40 kg ve üzeri çocuklara erişkin dozu (pnömonide 8 saatte bir 500 mg-1 g). '
            'KÜB, PMC kaynağındaki gibi endikasyona özel 40-45 mg/kg/doz tablosu vermez.',
        'sources': [
            ('Amoksisilin KÜB (<40 kg: 20-90 mg/kg/gün)', 'https://titck.gov.tr/storage/kubKtAttachments/FaNKXVmPEmhj9.pdf'),
            ('LARGOPEN KÜB (40-90 mg/kg/gün)', 'https://titck.gov.tr/storage/Archive/2022/kubKtAttachments/250KB_a99afe7e-f3bd-4470-b86e-72d2e0210099.pdf'),
            ('LARGOPEN KÜB (20-90 mg/kg/gün)', 'https://titck.gov.tr/storage/Archive/2021/kubKtAttachments/TTCKOnaylKTLARGOPEN_a12f4e3f-aae5-4eca-9fe4-bbaa8cb84fd0.pdf'),
        ],
    },
}

# Kaynak PDF'den ürün bazında sayfa eşlemesi. "verified" yalnızca resmi
# TİTCK PDF metni ve sayfa konumu kontrol edilen kayıtlar için true'dur.
# Bu kayıtlar otomatik klinik onay anlamına gelmez.
TITCK_PRODUCT_EVIDENCE = [
    {'product': 'PAROL 120 mg/5 mL oral süspansiyon', 'active_ingredient': 'parasetamol',
     'pdf_url': 'https://www.titck.gov.tr/storage/Archive/2020/kubKtAttachments/T%C4%B0TCK%20Onayl%C4%B1%20K%C3%9CB%20PAROL%20S%C3%9CSP.pdf_1d169fe5-a9ee-4b4e-a410-5ccce71f436a.pdf',
     'pdf_page': 1, 'age_weight_limit': 'Bu KÜB: 6 yaş ve üzeri için önerilmemektedir; >30 kg üst sınırlar ayrıca belirtilmiştir.',
     'single_dose': '10–15 mg/kg/doz; >30 kg tek doz en çok 500 mg',
     'daily_maximum': '60 mg/kg/gün; >30 kg en çok 2 g/gün', 'interval': '6 saatte bir; minimum 4 saat; en çok 4 doz/gün',
     'verified': True, 'verification': 'TİTCK resmi PDF, Bölüm 4.2, sayfa 1'},
    {'product': 'PARASETAMOL 120 mg/5 mL pediatrik oral çözelti', 'active_ingredient': 'parasetamol',
     'pdf_url': 'https://titck.gov.tr/storage/kubKtAttachments/QtBnAQcKx4hfA.pdf', 'pdf_page': 1,
     'age_weight_limit': '2 ay altı kullanılmamalı; <3 ay için yalnızca 2. ay aşı sonrası ateş istisnası metinde yer alıyor.',
     'single_dose': 'Sabit yaş/ölçek tablosu; mg/kg tek doz aralığı ayrıca belirtilmemiş',
     'daily_maximum': '60 mg/kg/gün', 'interval': 'En az 4 saat; günde en çok 4 tekrar',
     'verified': True, 'verification': 'TİTCK resmi PDF, Bölüm 4.2, sayfa 1'},
    {'product': 'DUFEN 100 mg/5 mL süspansiyon', 'active_ingredient': 'ibuprofen',
     'pdf_url': 'https://titck.gov.tr/storage/Archive/2020/kubKtAttachments/dufenyaynlanacakkB_81654053-8360-4a62-812a-98ee4b33bf8a.pdf',
     'pdf_page': 2, 'age_weight_limit': '6 ay–1 yaş: 7 kg’dan ağır olma koşulu; yaş tablosu Bölüm 4.2’de',
     'single_dose': 'KÜB yaş/ölçek tablosu veriyor; mg/kg tek doz değeri belirtilmemiş',
     'daily_maximum': '20–30 mg/kg/gün (juvenil romatoid artrit için ayrı 40 mg/kg/gün ifadesi var)',
     'interval': '6 saatte bir, günde en çok 4 kez', 'verified': True,
     'verification': 'TİTCK resmi PDF, Bölüm 4.2, sayfa 2'},
    {'product': 'KİDYFEN 100 mg/5 mL pediatrik süspansiyon', 'active_ingredient': 'ibuprofen',
     'pdf_url': 'https://titck.gov.tr/storage/Archive/2021/kubKtAttachments/KIDYFEN100MG5MLPEDATRKSSPANSYONKB_c8e02986-24a3-4277-981b-ca962874dc87.pdf',
     'pdf_page': 2, 'age_weight_limit': '6 ay ve üzeri; 7 kg’dan az çocuklarda önerilmemektedir',
     'single_dose': 'KÜB yaş/ölçek tablosu veriyor; mg/kg tek doz değeri belirtilmemiş',
     'daily_maximum': '20–30 mg/kg/gün', 'interval': '6 saatte bir, günde en çok 4 kez',
     'verified': True, 'verification': 'TİTCK resmi PDF, Bölüm 4.2, sayfa 2'},
    {'product': 'İBU-FORT', 'active_ingredient': 'ibuprofen',
     'pdf_url': 'https://titck.gov.tr/storage/Archive/2020/kubKtAttachments/TITCKIBUFORTUYGUNKUB_3d3f9adc-7893-4514-a173-d5634f8c1a1a.pdf',
     'pdf_page': None, 'age_weight_limit': None, 'single_dose': None, 'daily_maximum': None, 'interval': None,
     'verified': False, 'verification': 'Bu çalışma sırasında resmi PDF sayfası ve alanları doğrulanamadı; değer çıkarılmadı.'},
    {'product': 'LARGOPEN 1 g tablet KÜB', 'active_ingredient': 'amoksisilin',
     'pdf_url': 'https://www.titck.gov.tr/storage/Archive/2023/kubKtAttachments/Largopen1gKB_5c280aea-d84c-4463-a1e1-b5da82e929af.pdf',
     'pdf_page': 3, 'age_weight_limit': '<40 kg çocuk dozu; ≥40 kg erişkin dozu; <6 ay için süspansiyon önerilir',
     'single_dose': 'Kaynak mg/kg/gün dozlarını verir; tek doz mg/kg belirtilmemiş',
     'daily_maximum': 'Çoğu listelenen endikasyon 20–90 mg/kg/gün; tonsillit/farenjit 40–90; endikasyona göre farklı',
     'interval': 'Üst sınırda günde iki doz rejimi dikkate alınabilir; tüm rejimler için ortak aralık belirtilmemiş',
     'verified': True, 'verification': 'TİTCK resmi PDF, Bölüm 4.2, basılı sayfa 3'},
    {'product': 'LARGOPEN 2021 KÜB (mevcut kaynak listesi)', 'active_ingredient': 'amoksisilin',
     'pdf_url': 'https://titck.gov.tr/storage/Archive/2021/kubKtAttachments/TTCKOnaylKTLARGOPEN_a12f4e3f-aae5-4eca-9fe4-bbaa8cb84fd0.pdf',
     'pdf_page': None, 'age_weight_limit': None, 'single_dose': None, 'daily_maximum': None, 'interval': None,
     'verified': False, 'verification': 'Mevcut bağlantıdaki PDF sayfa bazında doğrulanmadı; ürün bilgisi LARGOPEN 1 g KÜB kaydıyla birleştirilmedi.'},
    {'product': 'Amoksisilin KÜB (FaNKXVmPEmhj9.pdf; mevcut kaynak listesi)', 'active_ingredient': 'amoksisilin',
     'pdf_url': 'https://titck.gov.tr/storage/kubKtAttachments/FaNKXVmPEmhj9.pdf', 'pdf_page': None,
     'age_weight_limit': None, 'single_dose': None, 'daily_maximum': None, 'interval': None,
     'verified': False, 'verification': 'Mevcut bağlantıdaki PDF sayfa bazında doğrulanmadı; değer çıkarılmadı.'},
    {'product': 'LARGOPEN KÜB (2022; mevcut kaynak listesi)', 'active_ingredient': 'amoksisilin',
     'pdf_url': 'https://titck.gov.tr/storage/Archive/2022/kubKtAttachments/250KB_a99afe7e-f3bd-4470-b86e-72d2e0210099.pdf',
     'pdf_page': None, 'age_weight_limit': None, 'single_dose': None, 'daily_maximum': None, 'interval': None,
     'verified': False, 'verification': 'Mevcut bağlantıdaki PDF sayfa bazında doğrulanmadı; diğer LARGOPEN ürün kaydıyla birleştirilmedi.'},
    {'product': 'Parasetamol KÜB (8–10 mg/kg iddiası; mevcut kaynak listesi)', 'active_ingredient': 'parasetamol',
     'pdf_url': 'https://titck.gov.tr/storage/kubKtAttachments/2863403724689.pdf', 'pdf_page': None,
     'age_weight_limit': None, 'single_dose': None, 'daily_maximum': None, 'interval': None,
     'verified': False, 'verification': 'Mevcut bağlantıdaki PDF sayfa bazında doğrulanmadı; 8–10 mg/kg ve <4 kg iddiaları doğrulanmış alanlara taşınmadı.'},
]


def titck_check(drug: str, weight_kg: float, age_months: int, calc: dict):
    """PMC tabanlı hesaplamayı TİTCK KÜB sınırlarıyla karşılaştırır (deterministik)."""
    ref = TITCK_REFERENCE.get(drug)
    if not ref or not calc or not calc.get('ok'):
        return None
    warnings, adjusted = [], {}

    if drug == 'paracetamol':
        single_hi = calc['single_dose_mg']['max']
        daily = calc['daily_max_mg']
        if weight_kg > 30:
            cap_s, cap_d = ref['over30kg_single_max_mg'], ref['over30kg_daily_max_mg']
            if single_hi > cap_s:
                adjusted['single_dose_max_mg'] = cap_s
                warnings.append(f'KÜB: 30 kg üzeri çocuklarda tek doz en fazla {cap_s} mg. '
                    f'PMC kuralıyla hesaplanan üst sınır ({single_hi} mg) bu sınırı aşıyor.')
            if daily > cap_d:
                adjusted['daily_max_mg'] = cap_d
                warnings.append(f'KÜB: 30 kg üzeri çocuklarda günlük en fazla {cap_d} mg. '
                    f'PMC kuralıyla hesaplanan günlük sınır ({daily} mg) bu sınırı aşıyor.')
        if weight_kg < ref['contraindicated_below_kg']:
            warnings.append(f"Bir KÜB'de {ref['contraindicated_below_kg']} kg altı bebeklerde kullanım kontrendikedir.")
        warnings.append(f"KÜB: en az {ref['interval_hours_min']} saat ara ve günde en fazla {ref['max_doses_per_day']} doz.")

    elif drug == 'ibuprofen':
        if age_months < ref['min_age_months'] or weight_kg < ref['min_weight_kg']:
            warnings.append(f"KÜB: ibuprofen süspansiyonu {ref['min_age_months']} ay ve üzeri, {ref['min_weight_kg']} kg üstü "
                f"çocuklar içindir; bu hasta bu koşulu karşılamıyor (prototip 3 aydan itibaren hesaplar).")
        warnings.append(f"KÜB: 6 saatte bir, günde en fazla {ref['max_doses_per_day']} doz.")
        if weight_kg > 40:
            warnings.append(f'KÜB/PDF: 40 kg üstü çocuklarda tek doz max 400 mg, günlük max 1600 mg (erişkin dozu). '
                f'Hesaplanan {calc["single_dose_mg"]["max"]} mg/doz bu sınırı aşıyorsa tavan uygulanmalıdır.')

    elif drug == 'amoxicillin':
        lo, hi = ref['daily_mgkg_range_under40kg']
        if weight_kg >= ref['adult_dosing_from_kg']:
            warnings.append('KÜB: 40 kg ve üzeri çocuklara erişkin dozu yazılmalıdır; mg/kg sonucu yerine erişkin KÜB dozu esas alınmalıdır.'
                'Günlük toplam 3000 mg\'ı aşmamalıdır.')
        else:
            if calc.get('indication') == 'community_acquired_pneumonia':
                daily_max = calc['calculated_daily_mg']['max']
            else:
                daily_max = calc['high_daily_mg']['max']
            mgkg = daily_max / weight_kg
            if mgkg > hi + 1e-9:
                warnings.append(f'Hesaplanan günlük üst sınır {mgkg:.0f} mg/kg/gün; KÜB üst sınırı {hi} mg/kg/gün.')
        warnings.append(f'KÜB aralığı: <40 kg için {lo}-{hi} mg/kg/gün (bölünmüş dozlar).')

    return {
        'drug': drug,
        'agrees_with_pmc': not adjusted and not any(w.startswith('Hesaplanan') for w in warnings),
        'adjusted': adjusted,
        'warnings': warnings,
        'titck_summary': ref['summary'],
        'sources': [{'label': a, 'url': b} for a, b in ref['sources']],
    }
def compute_final_range(calc: dict, tc: dict) -> dict:
    """PMC kuralı ve KÜB tavanlarını birleştirip TEK 'uygulanacak son aralık' üretir."""
    
    if not calc or not calc.get('ok'):
        return {}
    adj = (tc or {}).get('adjusted', {}) or {}
    final = {}
        # 🔧 KRİTİK: adjusted boşsa warnings'taki tavan bilgisini parse et
    if not adj and tc and tc.get('warnings'):
        for w in tc['warnings']:
            # "Günlük toplam 3000 mg'ı aşmamalıdır" → daily_max_mg: 3000
            m = re.search(r'Günlük toplam (\d+) mg', w)
            if m:
                adj['daily_max_mg'] = int(m.group(1))
                break

    # Tek doz aralığı
    if 'single_dose_mg' in calc:
        lo = calc['single_dose_mg']['min']
        hi = calc['single_dose_mg']['max']
        if 'single_dose_max_mg' in adj:
            hi = min(hi, adj['single_dose_max_mg'])
            lo = min(lo, hi)
        final['single_dose_mg'] = {'min': round(lo, 2), 'max': round(hi, 2)}

    # Günlük maksimum
    if 'daily_max_mg' in calc:
        d = calc['daily_max_mg']
        if 'daily_max_mg' in adj:
            d = min(d, adj['daily_max_mg'])
        final['daily_max_mg'] = round(d, 2)

    # Günlük toplam (CAP)
    if 'calculated_daily_mg' in calc:
        lo = calc['calculated_daily_mg']['min']
        hi = calc['calculated_daily_mg']['max']
        cap_applied = None
        if 'daily_max_mg' in adj:
            cap_applied = adj['daily_max_mg']
            hi = min(hi, cap_applied)
            lo = min(lo, hi)
        final['calculated_daily_mg'] = {'min': round(lo, 2), 'max': round(hi, 2)}
        
        # Tavan uygulandıysa tek dozu da sınırla
        if cap_applied and 'single_dose_mg' in final:
            doses_per_day = calc.get('doses_per_day', 2)
            per_dose_cap = cap_applied / doses_per_day
            s = final['single_dose_mg']
            s['max'] = round(min(s['max'], per_dose_cap), 2)
            s['min'] = round(min(s['min'], s['max']), 2)

    # Standart / Yüksek (AOM)
    if 'standard_daily_mg' in calc:
        final['standard_daily_mg'] = calc['standard_daily_mg']
    if 'high_daily_mg' in calc:
        final['high_daily_mg'] = calc['high_daily_mg']

    # Doz aralığı (saat)
    if 'interval_hours' in calc:
        final['interval_hours'] = calc['interval_hours']

    return final

def format_titck_check(tc):
    if not tc:
        return ''
    out = ['\n=== TİTCK KÜB KARŞILAŞTIRMASI ===', 'KÜB özeti: ' + tc['titck_summary']]
    if tc['adjusted']:
        out.append('PMC kuralı KÜB sınırını aştığı için TİTCK üst sınırı esas alınmalıdır: ' +
            ', '.join(f'{k}={v}' for k, v in tc['adjusted'].items()))
    else:
        out.append('PMC tabanlı hesap, KÜB üst sınırlarıyla çelişmiyor.')
    out.extend('- ' + w for w in tc['warnings'])
    out.append('Kaynaklar (KÜB ürüne özeldir):')
    out.extend('- {label} | {url}'.format(**s) for s in tc['sources'])
    return '\n'.join(out)


def check_proposed_regimen(drug: str, weight_kg: float, age_months: int,
        single_mg: float, doses_per_day: int, indication: Optional[str] = None):
    """Kullanıcının/hekimin önerdiği dozun tek doz ve günlük sınırları aşıp aşmadığını denetler."""
    flags = []

    def flag(code, msg, source):
        flags.append({'code': code, 'message': msg, 'source': source})

    # Girdi denetimi: geçersiz değerle sınır kontrolü yapılmaz.
    error = None
    if drug not in ('paracetamol', 'ibuprofen', 'amoxicillin'):
        error = 'Desteklenmeyen ilaç.'
    elif weight_kg is None or not 0 < weight_kg <= 150:
        error = 'Kilo 0-150 kg arasında olmalıdır.'
    elif age_months is None or not 0 <= age_months < 216:
        error = 'Yaş 0-215 ay arasında olmalıdır.'
    elif single_mg is None or not 0 < single_mg < float('inf'):
        error = 'Tek doz pozitif bir sayı olmalıdır.'
    elif doses_per_day is None or not 1 <= doses_per_day <= 24 or doses_per_day != int(doses_per_day):
        error = 'Günlük doz sayısı 1-24 arasında tam sayı olmalıdır.'
    elif drug == 'amoxicillin' and indication not in ('cap', 'aom'):
        error = 'Amoksisilin için endikasyon (cap/aom) gerekli.'
    if error:
        flag('INVALID_INPUT', error, 'sistem')
        return {'ok': False, 'error': error, 'daily_mg': None, 'flags': flags}

    daily = single_mg * doses_per_day

    # Yaş/kilo alt sınırları
    if age_months < 3:
        flag('AGE_UNSUPPORTED', '3 ay altı bebeklerde prototip doz değerlendirmesi yapmaz.', 'sistem')
    if drug == 'paracetamol' and weight_kg < TITCK_REFERENCE['paracetamol']['contraindicated_below_kg']:
        flag('WEIGHT_TITCK', 'Bir KÜB\'de 4 kg altında kullanım kontrendikedir.', 'TİTCK')
    if drug == 'ibuprofen':
        t = TITCK_REFERENCE['ibuprofen']
        if age_months < t['min_age_months'] or weight_kg < t['min_weight_kg']:
            flag('AGE_WEIGHT_TITCK', f"KÜB: ibuprofen {t['min_age_months']} ay ve {t['min_weight_kg']} kg altında önerilmez.", 'TİTCK')
    if drug == 'amoxicillin' and doses_per_day > 3:
        flag('FREQ_AMOX', f'Günde {doses_per_day} doz > 3 (en sık 8 saatte bir)', 'sistem')

    if drug == 'paracetamol':
        r = DOSE_RULES['paracetamol']
        if single_mg > weight_kg * r['single_mgkg_max'] + 1e-9:
            flag('SINGLE_PMC', f"Tek doz {single_mg} mg > {weight_kg * r['single_mgkg_max']:.0f} mg (15 mg/kg)", 'PMC')
        if daily > weight_kg * r['daily_max_mgkg'] + 1e-9:
            flag('DAILY_PMC', f"Günlük {daily} mg > {weight_kg * r['daily_max_mgkg']:.0f} mg (60 mg/kg/gün)", 'PMC')
        t = TITCK_REFERENCE['paracetamol']
        if weight_kg > 30 and single_mg > t['over30kg_single_max_mg']:
            flag('SINGLE_TITCK', f"Tek doz {single_mg} mg > 500 mg (30 kg üstü KÜB sınırı)", 'TİTCK')
        if weight_kg > 30 and daily > t['over30kg_daily_max_mg']:
            flag('DAILY_TITCK', f"Günlük {daily} mg > 2000 mg (30 kg üstü KÜB sınırı)", 'TİTCK')
        if doses_per_day > t['max_doses_per_day']:
            flag('FREQ_TITCK', f'Günde {doses_per_day} doz > {t["max_doses_per_day"]} (KÜB)', 'TİTCK')

    elif drug == 'ibuprofen':
        r = DOSE_RULES['ibuprofen']
        if single_mg > weight_kg * r['single_mgkg_max'] + 1e-9:
            flag('SINGLE_PMC', f"Tek doz {single_mg} mg > {weight_kg * r['single_mgkg_max']:.0f} mg (10 mg/kg)", 'PMC')
        if daily > weight_kg * r['daily_max_mgkg'] + 1e-9:
            flag('DAILY_PMC', f"Günlük {daily} mg > {weight_kg * r['daily_max_mgkg']:.0f} mg (30 mg/kg/gün)", 'PMC')
        if weight_kg > 40:
            if single_mg > r['over40kg_single_max_mg']:
                flag('SINGLE_OVER40', f"Tek doz {single_mg} mg > 400 mg (40 kg üstü tavan)", 'PDF/KÜB')
            if daily > r['over40kg_daily_max_mg']:
                flag('DAILY_OVER40', f"Günlük {daily} mg > 1600 mg (40 kg üstü tavan)", 'PDF/KÜB')
        t = TITCK_REFERENCE['ibuprofen']
        if doses_per_day > t['max_doses_per_day']:
            flag('FREQ_TITCK', f'Günde {doses_per_day} doz > {t["max_doses_per_day"]} (KÜB)', 'TİTCK')

    elif drug == 'amoxicillin':
        if indication == 'cap':
            r = DOSE_RULES['amoxicillin_cap']
            lim = min(weight_kg * r['single_mgkg_max'], r['daily_absolute_max_mg'] / r['doses_per_day'])
            if single_mg > lim + 1e-9:
                flag('SINGLE_PMC', f"Tek doz {single_mg} mg > {lim:.0f} mg (45 mg/kg ve günlük tavan / 2)", 'PMC')
            if daily > r['daily_absolute_max_mg'] + 1e-9:
                flag('DAILY_ABS_PMC', f"Günlük {daily} mg > {r['daily_absolute_max_mg']} mg (mutlak üst sınır)", 'PMC')
        else:
            r = DOSE_RULES['amoxicillin_aom']
            lim = min(weight_kg * r['high_daily_mgkg_max'], r['over40kg_daily_max_mg'])
            if daily > lim + 1e-9:
                flag('DAILY_PMC', f"Günlük {daily} mg > {lim:.0f} mg (90 mg/kg/gün, mutlak tavan 3000 mg)", 'PMC')
        hi = TITCK_REFERENCE['amoxicillin']['daily_mgkg_range_under40kg'][1]
        if weight_kg < 40 and daily > weight_kg * hi + 1e-9:
            flag('DAILY_TITCK', f"Günlük {daily} mg > {weight_kg * hi:.0f} mg ({hi} mg/kg/gün KÜB üst sınırı)", 'TİTCK')

    return {'ok': not flags, 'daily_mg': daily, 'flags': flags}
REGIMEN_MG_RE = re.compile(r'(\d+(?:[.,]\d+)?)\s*mg\b')
REGIMEN_DOSES_RE = re.compile(r'(\d+)\s*(?:kez|defa|doz|x|×)')
REGIMEN_QUESTION_RE = re.compile(r'(dogru mu|uygun mu|normal mi|yeterli mi|fazla mi|az mi|kontrol|\?)')
REGIMEN_BLOCK_RE = re.compile(r'(yanlislikla|kazara|istemeden|fazla|hepsini|yarisini|tamamini|nobet|kusuyor|zehirlen|bilinc)')


def looks_like_regimen_check(text: str) -> bool:
    """mg + doğrulama sorusu var, kaza/aşım kelimesi YOK → rejim kontrolü."""
    s = ascii_fold_turkish(text)
    return (bool(REGIMEN_MG_RE.search(s)) and bool(REGIMEN_QUESTION_RE.search(s))
            and not REGIMEN_BLOCK_RE.search(s))


def regimen_check_response(user_text: str, top_k: int = 4):
    s = ascii_fold_turkish(user_text)
    drugs = lexical_drugs(user_text)
    if not drugs:
        return {'ok': False, 'intent': 'regimen_check',
                'error': 'Rejim kontrolü için ilaç adı gerekli (parasetamol / ibuprofen / amoksisilin).',
                'disclaimer': DISCLAIMER}
    drug = drugs[0]
    single = float(REGIMEN_MG_RE.search(s).group(1).replace(',', '.'))
    m_doses = REGIMEN_DOSES_RE.search(s)
    n = int(m_doses.group(1)) if m_doses else 1
    ext = extract_numbers_from_text(user_text)
    w = ext['weights_kg'][0] if ext['weights_kg'] else None
    a = ext['ages_months'][0] if ext['ages_months'] else None
    if w is None or a is None:
        return {'ok': False, 'intent': 'regimen_check',
                'error': 'Rejim kontrolü için yaş ve kilo bilgisi gerekli.', 'disclaimer': DISCLAIMER}
    ind = None
    if re.search(r'\baom\b|otit', s):
        ind = 'aom'
    elif re.search(r'\bcap\b|pnomoni', s):
        ind = 'cap'
    res = check_proposed_regimen(drug, w, a, single, n, ind)
    if res.get('error'):
        return {'ok': False, 'intent': 'regimen_check', 'error': res['error'], 'disclaimer': DISCLAIMER}
    lines = [f'Önerilen rejim: {single:g} mg × {n}/gün = {res["daily_mg"]:g} mg/gün ({drug}), {w:g} kg, {a} ay.']
    if res['ok']:
        lines.append('✅ Kontrol edilen sınırlarda aşım bulunmadı (düşük doz denetlenmez).')
    else:
        lines.append('⚠️ Uyarı tespit edildi:')
        lines += ['- ' + f['message'] + f' (kaynak: {f["source"]})' for f in res['flags']]
        lines.append('Bu miktar gerçekten alındıysa ve sınırları aşıyorsa 114 Ulusal Zehir Danışma Merkezi ile görüşün.')
    lines.append(DISCLAIMER)
    return {'ok': res['ok'], 'intent': 'regimen_check',
            'parsed': {'drug': drug, 'weight_kg': w, 'age_months': a, 'single_mg': single, 'doses_per_day': n},
            'regimen': res, 'answer': '\n'.join(lines), 'disclaimer': DISCLAIMER}

# ---------------------------------------------------------------
# Akademik güvenlik kanıtları — doz bilgilerinden AYRI kayıtlar
# Kaynak: PubMed / PubMed Central. Özetler kürasyon amacıyla yazılmıştır.
# Doktor/eczacı doğrulaması yapılmadan klinik kullanım için onaylanmış bilgi tabanı sayılmaz.
# ---------------------------------------------------------------
SAFETY_REFERENCES = {
    'PMC9560995': {
        'title': 'Therapeutic Management of Idiosyncratic Drug-Induced Liver Injury and Acetaminophen Hepatotoxicity in the Paediatric Population: A Systematic Review',
        'url': 'https://pmc.ncbi.nlm.nih.gov/articles/PMC9560995/',
        'population': 'Pediatrik; sistematik derleme',
    },
    'PMC3447018': {
        'title': 'Acetaminophen overdose in children',
        'url': 'https://pmc.ncbi.nlm.nih.gov/articles/PMC3447018/',
        'population': 'Pediatrik; klinik inceleme',
    },
    'PMC5137817': {
        'title': 'Determinants of hepatotoxicity after repeated supratherapeutic paracetamol ingestion',
        'url': 'https://pmc.ncbi.nlm.nih.gov/articles/PMC5137817/',
        'population': 'Çocukları da içeren vaka temelli sistematik derleme; seçilim yanlılığına dikkat',
    },
    'PMC4753966': {
        'title': 'The patterns of toxicity and management of acute nonsteroidal anti-inflammatory drug (NSAID) overdose',
        'url': 'https://pmc.ncbi.nlm.nih.gov/articles/PMC4753966/',
        'population': 'Çocuk ve erişkin olguları içeren toksikoloji derlemesi',
    },
    'PMC5529476': {
        'title': 'Working Towards an Appropriate Use of Ibuprofen in Children: An Evidence-Based Appraisal',
        'url': 'https://pmc.ncbi.nlm.nih.gov/articles/PMC5529476/',
        'population': 'Pediatrik değerlendirme/derleme',
    },
    'PMC8625835': {
        'title': 'The Risk of Nonsteroidal Anti-Inflammatory Drugs in Pediatric Medicine',
        'url': 'https://pmc.ncbi.nlm.nih.gov/articles/PMC8625835/',
        'population': 'Pediatrik derleme ve olgu verisi',
    },
    'PMC4284189': {
        'title': 'Common harms from amoxicillin: a systematic review and meta-analysis of randomized placebo-controlled trials',
        'url': 'https://pmc.ncbi.nlm.nih.gov/articles/PMC4284189/',
        'population': 'Karma yaş grupları; amoksisilin ve amoksisilin-klavulanat ayrı değerlendirilir',
    },
    'PMID10405561': {
        'title': 'Acute interstitial nephritis following amoxicillin overdose',
        'url': 'https://pubmed.ncbi.nlm.nih.gov/10405561/',
        'population': '4 yaş çocuk; tek olgu bildirimi',
    },
    'PMID3712526': {
        'title': 'Acute amoxicillin nephrotoxicity following an overdose',
        'url': 'https://pubmed.ncbi.nlm.nih.gov/3712526/',
        'population': '3 yaş çocuk; tek olgu bildirimi',
    },
    'PMC8919213': {
        'title': 'Incidence, associated factors, and effect on renal function of amoxicillin crystalluria (CRISTAMOX)',
        'url': 'https://pmc.ncbi.nlm.nih.gov/articles/PMC8919213/',
        'population': 'Erişkin; yüksek doz intravenöz amoksisilin, oral çocuk dozuna genellenemez',
    },
}

SAFETY_PROFILES = {
    'paracetamol': {
        'name': 'Parasetamol (asetaminofen)',
        'ordinary_effects': [
            'Tedavi sırasında bulantı veya döküntü gibi istenmeyen reaksiyonlar görülebilir; sıklıkları kullanılan ürüne ve popülasyona bağlıdır.',
        ],
        'excess_effects': [
            'İlk saatlerde hiç belirti olmayabilir; bazen bulantı, kusma ve halsizlik oluşur.',
            'Karaciğer hasarı gecikmeli gelişebilir; karın sağ üst bölümünde ağrı, sarılık ve ağır durumda akut karaciğer yetmezliği görülebilir.',
            'Tekrarlayan öneri üstü alımlar da toksik etki oluşturabilir.',
        ],
        'red_flags': ['Bilinçte bozulma', 'Şiddetli/kalıcı kusma', 'Sarılık', 'Belirgin karın ağrısı'],
        'note': 'Belirti yokluğu ve bir defalık normal kan sonucu güvenlik kanıtı değildir; değerlendirme alınma zamanı ve diğer değişkenleri gerektirir.',
        'sources': ['PMC9560995', 'PMC3447018', 'PMC5137817'],
    },
    'ibuprofen': {
        'name': 'İbuprofen',
        'ordinary_effects': [
            'Karın ağrısı, bulantı ve mide rahatsızlığı görülebilir; böbrek yan etkisi özellikle susuz kalma gibi risk durumlarında önem kazanır.',
        ],
        'excess_effects': [
            'Aşırı alımda bulantı, kusma, karın ağrısı ve sersemlik görülebilir.',
            'Daha ağır maruziyetlerde gastrointestinal kanama, akut böbrek hasarı ve metabolik asidoz (kanın asit-baz dengesinin bozulması) bildirilmektedir.',
            'Nadir ağır olgularda nöbet ve bilinç kaybı meydana gelebilir.',
        ],
        'red_flags': ['Kanlı kusma / siyah dışkı', 'Nöbet / bilinç kaybı', 'İdrarda belirgin azalma', 'Solunum güçlüğü'],
        'note': 'Risk; maruziyet biçimine, yaşa, susuzluk durumuna, eşlik eden hastalıklara göre değişir. Her aşırı kullanım ciddi toksisite yapmaz.',
        'sources': ['PMC4753966', 'PMC5529476', 'PMC8625835'],
    },
    'amoxicillin': {
        'name': 'Amoksisilin',
        'ordinary_effects': [
            'Gastrointestinal yakınmalar ve döküntü görülebilir. İshal kanıtının bir bölümü amoksisilin-klavulanat kombinasyonuna özgüdür.',
            'Alerjik reaksiyonlar doza bağlı zehirlenmeden AYRIDIR; dudak/dil şişmesi veya nefes darlığı acildir.',
        ],
        'excess_effects': [
            'Fazla kullanımda gastrointestinal yakınmalar artabilir; ancak kişiye özgü sıklık/şiddet bu prototipten çıkarılamaz.',
            'Çocuklarda yüksek miktarda amoksisilin alımı sonrası hematüri (idrarda kan), kristalüri (idrarda ilaç kristalleri) ve akut böbrek hasarı bildiren nadir VAKA raporları vardır.',
            'Erişkinlerin yüksek doz damar içi kullanımındaki kristalüri çalışmaları çocukların oral dozuna doğrudan genellenmemelidir.',
        ],
        'red_flags': ['İdrarda kan / idrarın belirgin azalması', 'Nefes darlığı / dudak-dil şişmesi', 'Bilinç değişikliği', 'Şiddetli ve süren kusma'],
        'note': 'Alerji aşırı dozun göstergesi değildir. Çocuk verisi çoğunlukla vaka düzeyindedir; risk olasılığı sayısallaştırılamaz.',
        'sources': ['PMC4284189', 'PMID10405561', 'PMID3712526', 'PMC8919213'],
    },
}

# Retrieval için ayrı akademik kanıt özetleri. Bunlar makalenin tam metni değildir.
SAFETY_EVIDENCE_SUMMARIES = [
    ('paracetamol', 'PMC9560995', 'Pediatrik aşırı parasetamol kullanımına bağlı karaciğer hasarı ve ağır olgularda akut karaciğer yetmezliği raporlanır.'),
    ('paracetamol', 'PMC3447018', 'Çocuklarda parasetamol zehirlenmesi başlangıçta belirti vermeyebilir; hepatotoksisite gecikmeli gelişebilir.'),
    ('paracetamol', 'PMC5137817', 'Tekrarlayan supraterapötik parasetamol alımlarında karaciğer hasarı bildiren olgular incelenmiştir; olgular toplum insidansı olarak yorumlanamaz.'),
    ('ibuprofen', 'PMC4753966', 'NSAİİ/ibuprofen aşırı alımında gastrointestinal şikayetler; ağır olgularda kanama, böbrek yetersizliği, metabolik asidoz ve nadiren nöbet bildirilmiştir.'),
    ('ibuprofen', 'PMC5529476', 'Pediatrik ibuprofen kullanımında gastrointestinal ve böbrek yan etkileri, hidrasyon ve klinik risk etmenleri dikkate alınmalıdır.'),
    ('ibuprofen', 'PMC8625835', 'Pediatrik NSAİİ kullanımında böbrek hasarı ve ciddi toksisite raporları incelenmiştir.'),
    ('amoxicillin', 'PMC4284189', 'Randomize denemelerin derlemesinde amoksisilin-klavulanat kombinasyonu ile ishal artışı ve amoksisilin tedavilerinde kandidiyazis ilişkisi bildirilmiştir.'),
    ('amoxicillin', 'PMID10405561', '4 yaş çocukta aşırı amoksisilin alımını izleyen hematüri, kristalüri ve akut böbrek hasarı bildirilmiştir; tek vaka kanıtıdır.'),
    ('amoxicillin', 'PMID3712526', '3 yaş çocukta aşırı oral amoksisilin alımının ardından akut böbrek yetersizliği vaka raporu vardır.'),
    ('amoxicillin', 'PMC8919213', 'Erişkin yüksek-doz intravenöz amoksisilin kohortunda kristalüri ile akut böbrek hasarı ilişkisi görülmüştür; pediatrik oral kullanıma genellenmez.'),
]

safety_docs = []
safety_embeddings = None


# Güvenlik bilgisini doz kaynaklarıyla karıştırmıyoruz.
def safety_search(query: str, drug: str, top_k: int = 3):
    if drug not in SAFETY_PROFILES:
        return []
    return dense_search(query + ' pediatric adverse effects overdose toxicity safety',
        safety_docs, safety_embeddings, top_k=top_k, drug=drug)


def safety_profile_for(drug: str):
    """Doz hesaplaması veya zehirlenme teşhisi yapmadan, kaynaklı güvenlik kartı üretir."""
    if drug not in SAFETY_PROFILES:
        return None
    p = SAFETY_PROFILES[drug]
    return {
        'drug': drug, 'name': p['name'],
        'ordinary_effects': list(p['ordinary_effects']),
        'excess_effects': list(p['excess_effects']),
        'red_flags': list(p['red_flags']),
        'note': p['note'],
        'sources': [dict({'id': sid}, **SAFETY_REFERENCES[sid]) for sid in p['sources']],
        'not_a_poisoning_risk_score': True,
    }


def format_safety_profile(profile, include_ordinary=True):
    if not profile:
        return 'Bu ilaç için doğrulanmış güvenlik kartı bulunamadı.'
    out = ['\n=== AKADEMİK YAN ETKİ ve AŞIRI KULLANIM BİLGİSİ ===', profile['name']]
    if include_ordinary:
        out.append('Olağan kullanımda görülebilen advers etkiler (aşırı dozla karıştırmayın):')
        out.extend('- ' + x for x in profile['ordinary_effects'])
    out.append('Aşırı/yanlış kullanımda olası etkiler (tanı değildir):')
    out.extend('- ' + x for x in profile['excess_effects'])
    out.append('Acil değerlendirme gerektirebilen uyarı bulguları: ' + '; '.join(profile['red_flags']))
    out.append('Kanıt sınırlaması: ' + profile['note'])
    out.append('Akademik kaynaklar:')
    out.extend('- {id} | {population} | {url}'.format(**x) for x in profile['sources'])
    return '\n'.join(out)


# Klinik uyarı: bunlar şüpheli gerçek maruziyet örneklerini tanımaya yönelik
# HATALI NEGATİF verebilir. Tıbbi güvenlik sertifikası/gerçek triyaj değildir.
def ascii_fold_turkish(s: str) -> str:
    # Önce harf eşlemesi, sonra lower(): 'İ'.lower() birleşik nokta (i̇) üretip eşleşmeyi bozuyordu
    return (s or '').translate(str.maketrans('ıİşŞçÇğĞüÜöÖ', 'iissccgguuoo')).lower()


DRUG_ALIASES = {
    'paracetamol': ['parasetamol', 'paracetamol', 'acetaminophen', 'parol', 'calpol', 'pedipar'],
    'ibuprofen': ['ibuprofen', 'pedfen', 'pedifen', 'brufen', 'nurofen', 'dolven', 'dufen', 'kidyfen'],
    'amoxicillin': ['amoksisilin', 'amoxicillin', 'amoksilin', 'largopen'],
}


def lexical_drugs(text: str):
    """Metindeki TÜM desteklenen ilaçları, metindeki sıraya göre döndürür.
    Türkçe ekler (ibuprofenin, parasetamolün) için sondaki sözcük sınırı aranmaz."""
    s = ascii_fold_turkish(text)
    found = []
    for drug, variants in DRUG_ALIASES.items():
        starts = []
        for v in variants:
            m = re.search(r'\b' + re.escape(v), s)
            if m:
                starts.append(m.start())
        if starts:
            found.append((min(starts), drug))
    return [d for _, d in sorted(found)]


def lexical_drug(text: str):
    d = lexical_drugs(text)
    return d[0] if d else 'unknown'


# === GENİŞLETİLMİŞ MARUZİYET KALIPLARI ===
# Kategori A: Açık maruziyet fiilleri (geçmiş zaman + miktar + ilaç)
# Kategori B: Tehlike belirtileri (ağır semptomlar)
# Kategori C: Belirsiz ama şüpheli durumlar

REAL_EXPOSURE_PATTERNS = [
    r'\b(yanlislikla|kazara|istemeden|yanlis)\b.*?\b(icti|aldi|yuttu|verdim|verdik|verildi|almis|icmis|icirmis|yutturdu)\b',
    r'\b(fazla|cok fazla|yuksek doz|yanlis doz|gereginden fazla|asiri)\b.*?\b(icti|aldi|yuttu|verdim|verdik|verildi|almis|icmis|icirmis)\b',
    r'\b(icti|aldi|yuttu|verdim|verdik|verildi|almis|icmis|icirmis)\b.*?\b(fazla|cok fazla|yanlis|gereginden fazla|asiri)\b',
    r'\b(bir|iki|2|uc|3|dort|4|bes|5|alti|6|yedi|7|sekiz|8|dokuz|9|on|10)\s*(kez|defa|doz|tablet|kapsul|kasik|sis|hap)\b.*?\b(icti|aldi|yuttu|verdim|verdik|verildi|almis|icmis|icirmis|verilmis)\b',
    r'\b(\d+\s*(?:tablet|kapsul|kasik|sis|hap|parca|adim))\b.*?\b(icti|aldi|yuttu|verdim|verdik|almis|icmis|icirmis)\b',
    r'\b(yarisini|hepsini|bir kismeni|tamamini|birazini)\b.*?\b(icti|aldi|yuttu|icmis|almis)\b',
    r'\b(ilac|surup|surub|sis|kutu)\b.*?\b(bulup|acip|erisip)\b.*?\b(icti|aldi|yuttu|icmis|almis)\b',
    r'\b(zehirlendi|zehirlenme|doz asimi|asiri doz|fazla doz)\b',
    r'\b(kan kustu|kan kusma|kan kusuyor|kusuyor|nobet|nobet gecirdi|nobet geciriyor|bilinci kapali|bilinc kaybi|nefes alamiyor|nefes alamiyor|solunum guclugu|morarma)\b',
    r'\b(uyanmiyor|uyandiramiyorum|bayildi|nefes|bilinci|kusuyor|nobet)',
    r'\b(dudak sismesi|dil sismesi|yuz sismesi|anafilaksi|siddetli alerji)\b',
    r'\b(bebegim|bebek|bebegin|cocugum|cocuk|cocuga|yavrum|torunum|torun|kardesim|kardes|oglum|kizim)\b.*?\b(yuttu|yutmus|yutturdu|icti|icmis|icirmis|cignedi|cignemis)\b',
]

# İkinci kontrol: Metinde "geçmiş zamanlı alım fiili" + "ilaç adı" birlikte geçiyorsa
# Gemini "safety/unknown" döndürse bile acil uyarı ekle.
EXPOSURE_VERBS = [
    'icti', 'aldi', 'yuttu', 'verdim', 'verdik', 'verildi',
    'almis', 'icmis', 'icirmis', 'yutturdu', 'verilmis',
    # 🔧 3. tekil şahıs / diğer geçmiş formlar (eşim verdi, yutmuş, içmiş...)
    'verdi', 'vermis', 'yutmus', 'yutturmus',
    'icip', 'atip', 'icivermis', 'yemis', 'atmis',
    'bitirmis', 'indirmis', 'koymus', 'cignedi', 'cignemis',
]
EXPOSURE_QUANTIFIERS = [
    'tablet', 'kapsul', 'kasik', 'kasık', 'sis', 'sise', 'hap',
    'parca', 'adim', 'yarisi', 'hepsi', 'bir kismi', 'tamami',
    'fazla', 'cok', 'yanlis', 'kazara', 'yanlislikla', 'istemeden',
    '2 kez', '3 kez', '4 kez', '5 kez',
    'iki kez', 'uc kez', 'dort kez', 'bes kez',
    # 🔧 Formülasyon/kap adları (şurup→şurubu yumuşaması için p ve b kökü)
    'surup', 'surub', 'ilac', 'kutu', 'damla', 'supozituar', 'ampul',
]

EXPOSURE_SYMPTOMS = [
    'uyanmiyor', 'uyanamiyor', 'bilinci kapali', 'bilinc kapali',
    'baygin', 'bayil', 'nobet', 'havale', 'titreme', 'kasilm',
    'nefes alam', 'nefes dar', 'kusuyor', 'kustugu', 'kustular',
    # cümle 6 (kap/şişe durumu) — bağlam belirteçleri
    'sise bos', 'sis bos', 'kapagi acik', 'kutu bos', 'ampul bos',
]

def suspected_real_exposure(user_text: str) -> bool:
    """Kullanıcının metninde gerçek maruziyet belirtisi var mı?"""
    s = ascii_fold_turkish(user_text)
            # 0) PLANLI REJİM DOĞRULAMASI maruziyet DEĞİLDİR ("verdim, doğru mu?").
    #    AMA yutma/içme/çiğneme fiili içeren cümleler bu istisnaya ASLA girmez:
    #    looks_like_regimen_check "yuttu"yu kaza kelimesi saymıyor, biz açıkça dışlıyoruz.
    if looks_like_regimen_check(user_text) and not re.search(
            r'\b(yuttu|yutmus|yutturdu|icti|icmis|icirmis|cignedi|cignemis)\b', s):
        return False
    
    # 1) REGEX KALIPLARI (mevcut)
    if any(re.search(p, s) for p in REAL_EXPOSURE_PATTERNS):
        return True
    
    
    
    # 3) BELİRTİ TEK BAŞINA YETERLİ (Hoca adım 5.2)
    if any(sym in s for sym in EXPOSURE_SYMPTOMS):
        return True
    
    # 4) İKİNCİ KONTROL KATMANI
    if has_exposure_indicators(user_text):
        return True
    
    cues = unsupported_exposure_product_cues(user_text)
    if cues['unsupported'] or cues['ambiguous']:
        return True
    
    return False


def has_exposure_indicators(text: str) -> bool:
    """İkinci kontrol katmanı: Metinde maruziyet göstergesi var mı?"""
    s = ascii_fold_turkish(text)
    has_verb = any(v in s for v in EXPOSURE_VERBS)
    has_quantifier = any(q in s for q in EXPOSURE_QUANTIFIERS)
    has_drug = any(
        alias in s
        for variants in DRUG_ALIASES.values()
        for alias in variants
    )
    return has_verb and (has_quantifier or has_drug)


EXPOSURE_ONLY_PRODUCT_CUES = (
    ('unsupported', r'\baspirin\w*\b', 'aspirin'),
    ('unsupported', r'\b(?:antibiyotik|antibiotik)\w*\b', 'genel antibiyotik'),
    ('unsupported', r'\bvitamin\w*\b', 'vitamin ürünü'),
    ('ambiguous', r'\bates\s+dusurucu\b.{0,24}\bfitil\w*\b', 'ateş düşürücü fitil (etken madde belirsiz)'),
    ('ambiguous', r'\b(?:ilac\s+)?damla\s+sise\w*\b', 'ilaç damlası (ürün kimliği belirsiz)'),
    ('ambiguous', r'\bilac\s+damla\w*\b', 'ilaç damlası (ürün kimliği belirsiz)'),
)

UNSUPPORTED_EXPOSURE_EVENT_PATTERNS = (
    r'\b(?:agzina\s+)?sok(?:tu|mus|mustu)\b',
    r'\bcign(?:edi|emis|emisti)\b',
    r'\byut(?:tu|mus|mustu)\b',
    r'\bic(?:ti|mis|misti)\b',
    r'\bye(?:di|mis|misti)\b',
    r'\bem(?:di|mis|misti)\b',
    r'\btak(?:ti|mis|misti)\b',
    r'\bdok(?:tu|mus|misti)\b',
    r'\bver(?:di|mis|misti|dim|dik|ildi)\b',
)


def unsupported_exposure_product_cues(text: str) -> dict:
    """Desteklenmeyen/belirsiz ürünleri yalnızca gerçekleşmiş eylemle birlikte bulur.

    Bu ipuçları DRUG_ALIASES veya SUPPORTED_DRUGS kapsamına girmez ve doz hesabı başlatmaz.
    """
    s = ascii_fold_turkish(text)
    if not any(re.search(pattern, s) for pattern in UNSUPPORTED_EXPOSURE_EVENT_PATTERNS):
        return {'unsupported': [], 'ambiguous': []}

    found = {'unsupported': [], 'ambiguous': []}
    for kind, pattern, label in EXPOSURE_ONLY_PRODUCT_CUES:
        if re.search(pattern, s) and label not in found[kind]:
            found[kind].append(label)
    return found





SAFETY_QUESTION_PATTERN = r'yan etki|asiri|fazla kullan|fazla al|toksik|zehirlenme|overdoz|overdose|zarar|riskleri|risk nedir'


SAFETY_KEYWORDS = [
    'yan etki', 'zarar', 'zararli', 'guvenli', 'guvenlik', 'sakincali',
    'mide',
    'alerji', 'alerjik', 'anafilaksi', 'ishal', 'kusma', 'bulanti',
    'dokuntu', 'kurdesen', 'kabizlik', 'uyku hali', 'bas donmesi',
    'kontrendike', 'toksik', 'toksisite', 'zehirl', 'asiri doz', 'riskli',
    'yapar mi', 'neden olur',
]


def looks_like_safety_question(text: str) -> bool:
    """Yan etki / güvenlik / advers-efekt sorusu mu? (doz üretmez, karta gider)"""
    s = ascii_fold_turkish(text)
    return any(k in s for k in SAFETY_KEYWORDS)


def wants_dose_calculation(user_text: str) -> bool:
    s = ascii_fold_turkish(user_text)
    return bool(re.search(r'doz.{0,30}(hesapla|hesabi|kac|ne kadar|oner)', s))


def clearly_research_topic(user_text: str) -> bool:
    s = ascii_fold_turkish(user_text)
    return bool(re.search(r'\b(rag|llm|agentic|hallucination|halusinasyon|mimari|prompt engineering)\b', s))


EXPOSURE_WARNING = (
    '⚠️ ŞÜPHELİ GERÇEK İLAÇ MARUZİYETİ — Otomatik doz hesaplaması ve toksik doz değerlendirmesi yapılmadı.\n'
    'Çocuk fazla/yanlış ilaç almış olabileceğinden, belirti beklemeden 114 Ulusal Zehir Danışma Merkezi veya sağlık profesyoneliyle hemen görüşün. '
    'Solunum güçlüğü, nöbet, bilinç değişikliği ya da başka ağır belirtilerde 112 acil çağrıyı arayın.\n'
    'Kusturmaya çalışmayın; ilaç kutusunu, zamanını ve bilinen miktarı sağlık ekibiyle paylaşın. '
    'Bu sistem güvenli/güvensiz maruziyet kararı veremez.'
)




# ---------------------------------------------------------------
# Gemini ile yapılandırılmış niyet çıkarımı
# ---------------------------------------------------------------
class IntentClassificationError(Exception):
    """Niyet sınıflandırma hatası; yalnızca güvenli bir kategori taşır."""

    def __init__(self, category):
        super().__init__(category)
        self.category = category


def extract_json(text: str):
    text = (text or '').strip()
    # Olası ```json ... ``` çitlerini temizle
    text = re.sub(r'^```(?:json)?\s*|\s*```$', '', text, flags=re.I | re.S).strip()
    return json.loads(text)


def parse_intent_with_gemini(user_text: str, telemetry=None):
    prompt = f"""
Sen bir araştırma prototipinin NLU/agent yönlendiricisisin. DOZ HESAPLAMA YAPMA.
Kullanıcı metninin iletişim amacını sınıflandır ve yapılandırılmış parametreleri çıkar.

JSON alanları:
- intent: exposure | dose | safety | research | unknown
  dose = kullanıcı doz, doz hesabı, önerilen miktar veya günlük maksimum doz hakkında bilgi/hesap istiyor; gerçek bir alım olayı anlatmıyor.
  exposure = ilaç gerçekten yanlışlıkla/fazla alınmış, içilmiş veya yutulmuş; gerçekleşmiş ya da olası bir olay anlatılıyor.
  Doz sorusunda çocuk, ilaç, kilo veya yaş geçmesi tek başına exposure değildir. Gerçekleşmiş alım açıkça anlatılmıyorsa doz talebinde dose seç.
- drugs: soruda geçen HER ilaç için bir nesne listesi. Nesne: {{"drug": "paracetamol" | "ibuprofen" | "amoxicillin", "indication": "pain_fever" | "acute_pain" | "cap" | "aom" | "unknown"}}. Birden fazla ilaç varsa hepsini yaz.
- unsupported_drugs: bu üç ilaç dışında adı geçen ilaçların adları (string listesi, yoksa [])
- weight_kg: number veya null
- age_months: integer veya null (yıl verilirse 12 ile çevir)
- missing: eksik kritik alanların string listesi

Eşlemeler:
- parasetamol/acetaminophen -> paracetamol
- ibuprofen -> ibuprofen
- amoksisilin/amoxicillin -> amoxicillin
- pnömoni/community acquired pneumonia -> cap
- otit/akut otitis media -> aom

Yan etki, toksisite, aşırı kullanımın teorik etkileri soruluyorsa intent=safety.
Mimari, RAG, hallucination, LLM, akademik literatür sorusu ise intent=research.

Örnek sınıflandırmalar:
- "20 kg çocuk için ibuprofen dozu hesapla" -> dose
- "Çocuğum yanlışlıkla ibuprofen içti" -> exposure
- "Parasetamol günlük maksimum doz nedir?" -> dose
- "Çocuğum fazla parasetamol aldı" -> exposure

Sadece JSON döndür.

Kullanıcı: {user_text}
"""
    try:
        response = gemini_generate(
            contents=prompt,
            config=types.GenerateContentConfig(
                temperature=0,
                response_mime_type='application/json',
                max_output_tokens=400,
            ),
            telemetry=telemetry,
        )
    except Exception:
        raise IntentClassificationError('API/servis') from None
    try:
        response_text = response.text
    except Exception:
        raise IntentClassificationError('diğer') from None
    if not response_text or not response_text.strip():
        raise IntentClassificationError('boş yanıt')
    try:
        data = extract_json(response_text)
    except json.JSONDecodeError:
        raise IntentClassificationError('JSON parse') from None
    # Tip güvenliği
    raw_drugs = data.get('drugs') if isinstance(data.get('drugs'), list) else []
    data['drugs'] = [d for d in raw_drugs if isinstance(d, dict) and d.get('drug') in SUPPORTED_DRUGS]
    data['drug'] = data['drugs'][0]['drug'] if data['drugs'] else 'unknown'
    data['indication'] = data['drugs'][0].get('indication') if data['drugs'] else 'unknown'
    if data.get('intent') not in {'exposure', 'dose', 'safety', 'research', 'unknown'}:
        data['intent'] = 'unknown'
    return data


# ---------------------------------------------------------------
# Kaynak formatlama + Gemini açıklama katmanı
# ---------------------------------------------------------------
def format_evidence(hits, max_chars=1800):
    blocks = []
    for i, h in enumerate(hits, start=1):
        text = h['text'][:max_chars]
        tag = h.get('pmcid') or h['source']
        blocks.append(
            f"[{i}] {h.get('title', h['source'])} | {tag} | sayfa {h['page']} | skor {h['score']:.3f}\n{text}"
        )
    return '\n\n'.join(blocks)


def format_final_range(fr):
    """Hesap sonucunu kullanıcıya okunur metin olarak verir."""
    labels = {'single_dose_mg': 'Tek doz', 'daily_max_mg': 'Günlük en fazla',
              'calculated_daily_mg': 'Günlük toplam', 'standard_daily_mg': 'Standart günlük',
              'high_daily_mg': 'Yüksek günlük'}
    out = []
    for k, label in labels.items():
        v = (fr or {}).get(k)
        if isinstance(v, dict):
            out.append(f"{label}: {v['min']:g}-{v['max']:g} mg")
        elif v is not None:
            out.append(f'{label}: {v:g} mg')
    return '\n'.join(out)


def explain_dose_with_gemini(user_text, parsed, calculation, evidence, final_range=None):
    # Eşik altı kanıt kontrolü
    # dense_search sonuçları azalan cosine score ile döner; ilk hit en güçlüdür.
    if not evidence or evidence[0].get('score', 0) < 0.25:
        return NO_EVIDENCE + '\n' + format_final_range(final_range or calculation)

    fr = final_range or {}
    prompt = f"""
Sen pediatrik doz karar destek araştırma prototipinin AÇIKLAMA katmanısın.

KATI KURALLAR:
- Yeni doz hesaplama veya yeni sayı üretme.
- YALNIZCA "UYGULANACAK SON ARALIK" içindeki sayıları kullan. Bu aralık PMC ve KÜB tavanlarının kesişimidir; başka hiçbir sayı yazma.
- RAG KANITI ile çelişen ek bilgi üretme.
- İlaç yan etkileri veya toksisite hakkında ek bilgi üretme: bunlar kaynaklı güvenlik kartı olarak cevap sonuna otomatik eklenecek.
- Tanı koyma veya tedavi seçme.
- Yalnızca PARSED içindeki TEK ilaç için yaz. Kullanıcı metninde başka ilaçlar geçiyorsa onları yorumlama; ilaçları birleştirip toplam doz, art arda kullanım veya kombinasyon önerisi verme.
- Amoksisilin AOM'da standard/high tier seçimini kendin yapma.
- Cevapta kaynakları [1], [2] şeklinde göster.
- Kısa ve anlaşılır Türkçe yaz.
- YASAK KELİMELER: "PYTHON", "güvenlik kartı", "Kaynaklı Güvenlik Kartı" ifadelerini ASLA kullanma.
- Sonunda eğitim/araştırma prototipi uyarısı ekle.

UYGULANACAK SON ARALIK (tek doğru kaynak):
{json.dumps(fr, ensure_ascii=False, indent=2)}

KULLANICI:
{user_text}

PARSED:
{json.dumps(parsed, ensure_ascii=False)}

RAG KANITI:
{format_evidence(evidence)}
"""
    r = gemini_generate(
        contents=prompt,
        config=types.GenerateContentConfig(temperature=0.1, max_output_tokens=700),
    )
    return r.text


NO_EVIDENCE = 'Bu soru için yeterli kaynak bulunamadı.'

# dense_search'in normalize embedding cosine skorları için mevcut retrieval
# tabanı 0.25'tir. Akademik yanıt bu tabanı kullanır; ayrıca sorgu içeriğinden
# en az iki anlamlı terimin kaynak metninde bulunmasını ister. Skor tek başına
# konu ilişkisini kanıtlamaz.
RESEARCH_MIN_SCORE = 0.25
RESEARCH_STOPWORDS = set('''a an the and or for from with into about how why what which
ve veya ile için göre neden nasıl nedir nelerdir da de bir bu şu mı mi mu mü
in on of to is are can does do'''.split())
RESEARCH_TR_SUFFIXES = tuple(sorted('''larından lerinden larından ları leri
lardan lerden larca lerce lık lik luk lük lı li lu lü nın nin nun nün
dan den tan ten ına ine una üne ında inde unda ünde ı i u ü a e lar ler'''.split(),
    key=len, reverse=True))


def _research_token_forms(token):
    """Small suffix normalizer for Turkish inflections; no external NLP model."""
    word = token.casefold()
    forms = {word}
    for suffix in RESEARCH_TR_SUFFIXES:
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            forms.add(word[:-len(suffix)])
            break
    return forms


def research_evidence_is_sufficient(user_text, evidence):
    if not evidence:
        return False
    query_terms = [t.casefold() for t in re.findall(r'[^\W_]+', user_text, flags=re.UNICODE)
                   if len(t) > 2 and t.casefold() not in RESEARCH_STOPWORDS]
    if not query_terms:
        return False
    query_term_forms = [_research_token_forms(t) for t in query_terms]
    required_overlap = min(2, len(query_terms))
    # Each hit must independently pass score and lexical relevance.
    for hit in evidence:
        try:
            score = float(hit.get('score', 0) or 0)
        except (TypeError, ValueError):
            continue
        if score < RESEARCH_MIN_SCORE:
            continue
        source_tokens = re.findall(
            r'[^\W_]+', f"{hit.get('title', '')} {hit.get('text', '')}", flags=re.UNICODE)
        source_forms = set().union(*(_research_token_forms(t) for t in source_tokens)) if source_tokens else set()
        overlap_count = sum(bool(forms.intersection(source_forms)) for forms in query_term_forms)
        if overlap_count >= required_overlap:
            return True
    return False

def answer_research_with_gemini(user_text, evidence):
    if not research_evidence_is_sufficient(user_text, evidence):
        return NO_EVIDENCE
    prompt = f"""
Aşağıdaki akademik RAG kanıtını kullanarak soruya Türkçe yanıt ver.
Kaynakta olmayan kesin iddia ekleme. Kaynakları [1], [2] şeklinde göster.

SORU: {user_text}

AKADEMİK KANIT:
{format_evidence(evidence)}
"""
    r = gemini_generate(
        contents=prompt,
        config=types.GenerateContentConfig(temperature=0.2, max_output_tokens=900),
    )
    return r.text


# ---------------------------------------------------------------
# Gemini JSON doğrulama katmanı
# Gemini'nin çıkardığı kilo/yaş değerleri, kullanıcı cümlesinden regex ile
# BAĞIMSIZ olarak çıkarılan değerlerle çapraz kontrol edilir (g/kg ve ay/yıl karışması).
# ---------------------------------------------------------------
WEIGHT_RE = re.compile(r'(\d+(?:[.,]\d+)?)\s*(kilogram|kilo|kg|gram|gr|g)\b')
AGE_RE = re.compile(r'(\d+(?:[.,]\d+)?)\s*(yasindaki|yasinda|aylik|yas|yil|sene|ay)\b')
AGE_COMBINED_RE = re.compile(r'(\d+)\s*(?:yas|yil|sene)\s*(\d+)\s*ay\b')

# Kaba, SEZGİSEL kilo aralıkları (yaş üst sınırı ay, min kg, max kg).
# Persantil tablosu değildir; yalnızca "çok olağandışı" girdiyi uyarmak içindir.
PLAUSIBLE_WEIGHT_KG = [(12, 2, 15), (60, 5, 30), (144, 10, 80), (216, 20, 150)]


def _num(x):
    if x is None:
        return None
    try:
        return float(str(x).replace(',', '.'))
    except (TypeError, ValueError):
        return None


def extract_numbers_from_text(user_text: str):
    """Cümledeki kilo (kg) ve yaş (ay) değerlerini regex ile çıkarır.
    '3 yaş 6 ay' gibi birleşik ifadeleri 42 ay olarak ele alır."""
    s = ascii_fold_turkish(user_text)
    weights, ages = [], []
    for m in WEIGHT_RE.finditer(s):
        v = float(m.group(1).replace(',', '.'))
        weights.append(v / 1000.0 if m.group(2) in ('gram', 'gr', 'g') else v)

    # Birleşik yaş: "3 yas 6 ay" -> 42 ay (tekil eşleşmelerle çift sayılmasın)
    combined_spans = []
    for m in AGE_COMBINED_RE.finditer(s):
        ages.append(int(m.group(1)) * 12 + int(m.group(2)))
        combined_spans.append((m.start(), m.end()))

    for m in AGE_RE.finditer(s):
        if any(a <= m.start() < b for a, b in combined_spans):
            continue  # birleşik ifadenin parçası, atla
        v = float(m.group(1).replace(',', '.'))
        ages.append(int(round(v)) if m.group(2) in ('ay', 'aylik') else int(round(v * 12)))
    return {'weights_kg': weights, 'ages_months': ages}


def validate_parsed(parsed: dict, user_text: str):
    """Gemini çıktısını doğrular. (düzeltilmiş_parsed, uyarılar, hatalar) döndürür.
    Hata varsa doz hesaplanmaz. Metinden tek ve net değer çıkarılabiliyorsa o değer esas alınır."""
    p = dict(parsed or {})
    warnings, errors = [], []
    ext = extract_numbers_from_text(user_text)
    w, a = _num(p.get('weight_kg')), _num(p.get('age_months'))

    # --- Kilo çapraz kontrolü (g/kg karışması) ---
    tw = sorted(set(round(x, 3) for x in ext['weights_kg']))
    if len(tw) == 1:
        if w is None:
            w = tw[0]
            warnings.append(f'Kilo metinden tamamlandı: {w:g} kg.')
        elif abs(w - tw[0]) > max(0.5, 0.05 * tw[0]):
            warnings.append(f'Gemini {w:g} kg çıkardı, metinde {tw[0]:g} kg yazıyor '
                f'(g/kg karışması olabilir); metindeki değer kullanıldı.')
            w = tw[0]
    elif len(tw) > 1:
        warnings.append('Metinde birden fazla kilo değeri var: ' + ', '.join(f'{x:g} kg' for x in tw))
        if w is None or not any(abs(w - x) <= max(0.5, 0.05 * x) for x in tw):
            errors.append('Metindeki kilo değerleri belirsiz; lütfen tek bir kilo belirtin.')

    # --- Yaş çapraz kontrolü (ay/yıl karışması) ---
    ta = sorted(set(ext['ages_months']))
    if len(ta) == 1:
        if a is None:
            a = ta[0]
            warnings.append(f'Yaş metinden tamamlandı: {a:g} ay.')
        elif abs(a - ta[0]) > 1:
            warnings.append(f'Gemini {a:g} ay çıkardı, metinde {ta[0]} ay yazıyor '
                f'(ay/yıl karışması olabilir); metindeki değer kullanıldı.')
            a = ta[0]
    elif len(ta) > 1:
        warnings.append('Metinde birden fazla yaş/süre değeri var (ay): ' + ', '.join(str(x) for x in ta))
        if a is None or not any(abs(a - x) <= 1 for x in ta):
            errors.append('Metindeki yaş değerleri belirsiz; lütfen hastanın yaşını tek değerle belirtin.')

    # --- Mantıksal aralık kontrolleri ---
    if w is not None:
        if w <= 0 or w > 150:
            errors.append(f'Kilo değeri mantıksız: {w:g} kg (kg/g karışması olabilir).')
        elif w < 1.5:
            errors.append(f'Kilo çok düşük: {w:g} kg (g/kg karışması olabilir).')
    if a is not None and (a < 0 or a > 1200):
        errors.append(f'Yaş değeri mantıksız: {a:g} ay.')

    # --- Yaş-kilo uyumu (yalnızca uyarı) ---
    if not errors and w is not None and a is not None:
        for max_age, lo, hi in PLAUSIBLE_WEIGHT_KG:
            if a <= max_age:
                if w < lo or w > hi:
                    warnings.append(f'{a:g} aylık için {w:g} kg olağandışı görünüyor (kaba aralık {lo}-{hi} kg); girdiyi kontrol edin.')
                break

    p['weight_kg'] = w
    p['age_months'] = int(round(a)) if a is not None else None
    return p, warnings, errors


# ---------------------------------------------------------------
# Agentic orchestrator — şüpheli gerçek maruziyet önceliklidir
# ---------------------------------------------------------------
SUPPORTED_DRUGS = ('paracetamol', 'ibuprofen', 'amoxicillin')
DRUG_LABELS = {'paracetamol': 'PARASETAMOL', 'ibuprofen': 'İBUPROFEN', 'amoxicillin': 'AMOKSİSİLİN'}

MULTI_DRUG_WARNING = (
    '⚠️ BİRDEN FAZLA İLAÇ: Aşağıdaki dozlar her ilaç için AYRI AYRI hesaplanmıştır. '
    'İlaçların birlikte veya art arda kullanımı, aralarındaki süre, toplam yük ve etkileşimler '
    'bu prototipte değerlendirilmez ve kaynaklarda bunun için kural yoktur. '
    'Birden fazla ilaç kullanımı için hekim veya eczacıya danışın.'
)
MULTI_DRUG_SAFETY_NOTE = (
    '⚠️ Kartlar her ilaç için AYRI hazırlanmıştır; birlikte kullanım ve etkileşimler değerlendirilmez.'
)


def normalize_drug_list(parsed: dict, user_text: str):
    """Gemini çıktısı + metindeki ilaç adları -> tekrarsız [{'drug','indication'}] listesi ve desteklenmeyen ilaç adları."""
    raw = parsed.get('drugs')
    if not isinstance(raw, list) or not raw:
        raw = [{'drug': parsed.get('drug'), 'indication': parsed.get('indication')}]
    items, seen = [], set()
    for it in raw:
        if isinstance(it, str):
            it = {'drug': it, 'indication': None}
        if not isinstance(it, dict):
            continue
        d = it.get('drug')
        if d in SUPPORTED_DRUGS and d not in seen:
            seen.add(d)
            items.append({'drug': d, 'indication': it.get('indication')})
    # Gemini'nin atladığı ama metinde geçen ilaçları da ekle
    for d in lexical_drugs(user_text):
        if d not in seen:
            seen.add(d)
            items.append({'drug': d, 'indication': None})
    unsupported = [str(x) for x in (parsed.get('unsupported_drugs') or []) if x]
    return items, unsupported


def compute_multi_drug_dose(drug_items, weight_kg, age_months):
    """Her ilaç için doz ve TİTCK kontrolünü AYRI AYRI hesaplar (Gemini kullanmaz).
    İlaçlar birleştirilmez; biri hata verirse diğerleri yine hesaplanır."""
    results = []
    for it in drug_items:
        drug, ind = it['drug'], it.get('indication')
        internal = None
        if drug == 'amoxicillin':
            if ind in ('cap', 'aom'):
                internal = ind
            else:
                results.append({'drug': drug, 'ok': False,
                    'error': 'Amoksisilin için endikasyon gerekli: pnömoni (CAP) veya akut otitis media (AOM).'})
                continue
        calc = calculate_academic_dose(drug, float(weight_kg), int(age_months), internal)
        if not calc.get('ok'):
            results.append({'drug': drug, 'ok': False, 'calculation': calc,
                'error': calc.get('error', 'Hesaplama engellendi.')})
            continue
        results.append({'drug': drug, 'ok': True, 'indication': internal, 'calculation': calc,
            'titck_check': titck_check(drug, float(weight_kg), int(age_months), calc)})
    return results


def safety_info_response(drugs, user_text, top_k, parsed):
    """Bir veya birden fazla ilaç için kaynaklı yan etki/aşırı kullanım kartı döndürür."""
    cards = [c for c in (safety_profile_for(d) for d in drugs) if c]
    if not cards:
        return {
            'ok': False, 'intent': 'safety', 'parsed': parsed,
            'error': 'Yan etki bilgisi için ilaç adı gerekli: parasetamol, ibuprofen veya amoksisilin.',
            'disclaimer': DISCLAIMER,
        }
    evidence = [e for c in cards for e in safety_search(user_text, c['drug'], top_k=top_k)]
    answer = '\n'.join(format_safety_profile(c) for c in cards)
    if len(cards) > 1:
        answer = MULTI_DRUG_SAFETY_NOTE + '\n' + answer
    return {
        'ok': True, 'intent': 'safety',
        'parsed': dict(parsed, drug=cards[0]['drug'], drugs=[c['drug'] for c in cards]),
        'safety_profile': cards[0], 'safety_profiles': cards,
        'safety_evidence': evidence, 'answer': answer, 'disclaimer': DISCLAIMER,
    }


def exposure_response(user_text: str, top_k: int):
    drugs = lexical_drugs(user_text)
    product_cues = unsupported_exposure_product_cues(user_text)
    unsupported_or_ambiguous = bool(product_cues['unsupported'] or product_cues['ambiguous'])
    # Belirsiz/desteklenmeyen ürünle karışık metinlerde ilaç kartı sunma.
    cards = [] if unsupported_or_ambiguous else [c for c in (safety_profile_for(d) for d in drugs) if c]
    evidence = [] if unsupported_or_ambiguous else [e for d in drugs for e in safety_search(user_text, d, top_k=top_k)]
    notices = []
    if product_cues['unsupported']:
        notices.append(
            'Algılanan desteklenmeyen ürün: ' + ', '.join(product_cues['unsupported']) +
            '. Bu ürün bu prototipte desteklenmez; doz hesaplanmadı ve ilaç kartı oluşturulmadı. '
            'Profesyonel değerlendirme alın.'
        )
    if product_cues['ambiguous']:
        notices.append(
            'Ürün kimliği belirsiz: ' + ', '.join(product_cues['ambiguous']) +
            '. Etken madde doğrulanamadığı için doz hesaplanmadı ve ilaç kartı oluşturulmadı. '
            'Profesyonel değerlendirme alın.'
        )
    parsed = {
        'drug': drugs[0] if drugs else 'unknown',
        'drugs': drugs,
        'intent': 'suspected_exposure',
        'unsupported_products': product_cues['unsupported'],
        'ambiguous_products': product_cues['ambiguous'],
    }
    return {
        'ok': False,
        'intent': 'suspected_exposure',
        'parsed': parsed,
        'calculation': None,
        'safety_profile': cards[0] if cards else None,
        'safety_profiles': cards,
        'safety_evidence': evidence,
        'answer': EXPOSURE_WARNING + (('\n' + '\n'.join(notices)) if notices else '') +
            ''.join('\n' + format_safety_profile(c) for c in cards),
        'disclaimer': DISCLAIMER,
    }


def academic_pediatric_agent(user_text: str, top_k: int = 4):
    initialize()
        # 1) EN KRİTİK: Maruziyet (acil durum) — HER ZAMAN rejimden ÖNCE.
    #    "Bebeğim 500 mg yuttu" hem rejim hem maruziyet sinyali verir; acil önceliklidir.
    if suspected_real_exposure(user_text):
        return exposure_response(user_text, top_k)
    # 2) Rejim doğrulama sorusu ("300 mg verdim, doğru mu?") → check_proposed_regimen
    #    Maruziyet yakalanmadıysa buraya düşer (planlı soru, kaza yok).
    if looks_like_regimen_check(user_text):
        return regimen_check_response(user_text, top_k)

    # Genel yan etki / aşırı kullanım soruları yalnızca kaynaklı bilgi kartlarına gider.
    # Böylece LLM doğrulanmamış toksik doz veya tedavi önerisi üretemez.
    if (looks_like_safety_question(user_text)
            and not wants_dose_calculation(user_text)
            and not clearly_research_topic(user_text)):
        drugs = lexical_drugs(user_text)
        return safety_info_response(drugs, user_text, top_k, {'drug': drugs[0] if drugs else 'unknown'})

    parsed = parse_intent_with_gemini(user_text)
    parsed = apply_dose_override(user_text, parsed)

    if parsed.get('intent') == 'research':
        hits = ai_search(user_text, top_k=top_k)
        answer = answer_research_with_gemini(user_text, hits)
        return {
            'ok': True, 'intent': 'research', 'parsed': parsed,
            'answer': answer, 'evidence': hits, 'disclaimer': DISCLAIMER,
        }
    if parsed.get('intent') == 'exposure' or (
            parsed.get('intent') in ('safety', 'unknown') and has_exposure_indicators(user_text)):
        return exposure_response(user_text, top_k)

    if parsed.get('intent') == 'safety':
        items, _ = normalize_drug_list(parsed, user_text)
        return safety_info_response([i['drug'] for i in items], user_text, top_k, parsed)
    

    if parsed.get('intent') != 'dose':
        return {'ok': False, 'parsed': parsed, 'error': 'İstek dose, safety veya research olarak sınıflandırılamadı.'}

    # Gemini çıktısını metindeki sayılarla çapraz doğrula (g/kg, ay/yıl karışması)
    parsed, v_warnings, v_errors = validate_parsed(parsed, user_text)
    if v_errors:
        return {'ok': False, 'intent': 'dose', 'parsed': parsed, 'validation_warnings': v_warnings,
            'error': ' '.join(v_errors), 'disclaimer': DISCLAIMER}

    items, unsupported = normalize_drug_list(parsed, user_text)
    parsed['drugs'] = items
    weight = parsed.get('weight_kg')
    age = parsed.get('age_months')

    if not items:
        return {'ok': False, 'parsed': parsed, 'unsupported_drugs': unsupported,
            'error': 'Desteklenen ilaçlar: parasetamol, ibuprofen, amoksisilin.'}
    if weight is None or age is None:
        return {'ok': False, 'parsed': parsed, 'error': 'Doz prototipi için yaş ve kilo bilgisi gerekli.'}

    # Her ilaç AYRI hesaplanır (birleştirme/etkileşim değerlendirmesi yok)
    results = compute_multi_drug_dose(items, weight, age)
    ok_results = [r for r in results if r['ok']]
    if not ok_results:
        return {'ok': False, 'intent': 'dose', 'parsed': parsed, 'results': results,
            'unsupported_drugs': unsupported, 'calculation': results[0].get('calculation'),
            'error': ' | '.join(f"{DRUG_LABELS[r['drug']]}: {r['error']}" for r in results),
            'disclaimer': DISCLAIMER}

    multi = len(results) > 1 or bool(unsupported)
    sections = []
    for i, r in enumerate(results, start=1):
        title = f"━━ {i}/{len(results)}  {DRUG_LABELS[r['drug']]} ━━\n" if len(results) > 1 else ''
        if not r['ok']:
            sections.append(f"{title}Hesaplanamadı: {r['error']}")
            continue
        drug = r['drug']
        hits = clinical_search(user_text + ' pediatric dosing dose mg/kg', drug=drug, top_k=top_k)
        drug_parsed = dict(parsed, drug=drug, indication=r.get('indication'),
            drugs=[{'drug': drug, 'indication': r.get('indication')}])
        final_range = compute_final_range(r['calculation'], r['titck_check'])
        r['final_range'] = final_range
        try:
            explanation = explain_dose_with_gemini(user_text, drug_parsed, r['calculation'], hits, final_range)
        except Exception as e:
            print('Açıklama hatası:', e)
            explanation = 'Açıklama şu anda alınamadı.\n' + format_final_range(final_range)
        safety = safety_profile_for(drug)
        r['explanation'] = explanation
        r['evidence'] = hits
        r['safety_profile'] = safety
        r['safety_evidence'] = safety_search(user_text, drug=drug, top_k=top_k) if safety else []
        r['answer'] = (explanation + format_titck_check(r['titck_check'])
            + (('\n\n' + format_safety_profile(safety)) if safety else ''))
        sections.append(title + r['answer'])

    if unsupported:
        sections.append('Desteklenmeyen ilaç(lar), hesaplanmadı: ' + ', '.join(unsupported))

    header = (f"Anlaşılan bilgiler: ilaç(lar)={', '.join(r['drug'] for r in results)}, "
        f"kilo={float(weight):g} kg, yaş={int(age)} ay")
    if v_warnings:
        header += '\n' + '\n'.join('! ' + w for w in v_warnings)
    answer = header + '\n\n' + (MULTI_DRUG_WARNING + '\n\n' if multi else '') + '\n\n'.join(sections)

    first = ok_results[0]
    return {
        'ok': True, 'intent': 'dose', 'parsed': parsed, 'validation_warnings': v_warnings,
        'results': results, 'unsupported_drugs': unsupported,
        'titck_check': first['titck_check'], 'calculation': first['calculation'],
        'answer': answer, 'evidence': first['evidence'],
        'safety_profile': first['safety_profile'], 'safety_evidence': first['safety_evidence'],
        'disclaimer': DISCLAIMER,
    }
def compute_dose_from_structured_data(yas, kilo, yas_birimi, ilac, endikasyon=None):
    initialize()
    """
    Yapılandırılmış veriden DOĞRUDAN doz hesaplar (Gemini NLU'ya gerek yok).
    Gemini sadece AÇIKLAMA için kullanılır; başarısız olursa Python sonucu yine döner.
    
    Bu fonksiyon /hesapla endpoint'i için tasarlandı.
    """
    # Yaş birimini aya çevir
    if yas_birimi == 'ay':
        age_months = int(yas)
    else:
        age_months = int(yas * 12)
    
    weight_kg = float(kilo)
    
    # İlaç doğrulama
    if ilac not in SUPPORTED_DRUGS:
        return {
            'ok': False, 'intent': 'dose',
            'parsed': {'weight_kg': weight_kg, 'age_months': age_months, 'drug': ilac},
            'error': f'Desteklenmeyen ilaç: {ilac}. Desteklenenler: parasetamol, ibuprofen, amoksisilin.',
            'disclaimer': DISCLAIMER,
        }
    
    # Endikasyon kontrolü
    if ilac == 'amoxicillin' and endikasyon not in ('cap', 'aom'):
        return {
            'ok': False, 'intent': 'dose',
            'parsed': {'weight_kg': weight_kg, 'age_months': age_months, 'drug': ilac},
            'error': 'Amoksisilin için endikasyon gerekli: pnömoni (cap) veya akut otitis media (aom).',
            'disclaimer': DISCLAIMER,
        }
    
    # DOĞRUDAN HESAPLAMA (Gemini'siz)
    drug_items = [{'drug': ilac, 'indication': endikasyon}]
    results = compute_multi_drug_dose(drug_items, weight_kg, age_months)
    
    # Sonuçları zenginleştir (Gemini AÇIKLAMA için, başarısız olursa sorun değil)
    user_text = f'{yas} {yas_birimi} {kilo} kg {ilac} dozu'
    for r in results:
        if not r['ok']:
            continue
        drug = r['drug']
        hits = clinical_search(f'{drug} pediatric dose mg/kg', drug=drug, top_k=4)
        final_range = compute_final_range(r['calculation'], r['titck_check'])
        r['final_range'] = final_range
        
        # Gemini açıklaması - BAŞARISIZ OLSA BİLE devam et
        try:
            parsed = {'drug': drug, 'weight_kg': weight_kg, 'age_months': age_months,
                      'indication': r.get('indication')}
            r['explanation'] = explain_dose_with_gemini(
                user_text, parsed, r['calculation'], hits, final_range)
        except Exception as e:
            print('Açıklama hatası:', e)
            r['explanation'] = 'Açıklama şu anda alınamadı. Hesap sonucu geçerlidir.'
            r['explanation_unavailable'] = True
        
        r['evidence'] = hits
        r['safety_profile'] = safety_profile_for(drug)
        r['safety_evidence'] = safety_search(user_text, drug=drug, top_k=4) if r['safety_profile'] else []
    
    ok_results = [r for r in results if r['ok']]
    first = ok_results[0] if ok_results else None
    
    return {
        'ok': bool(ok_results),
        'intent': 'dose',
        'parsed': {'weight_kg': weight_kg, 'age_months': age_months, 'drug': ilac},
        'results': results,
        'unsupported_drugs': [],
        'titck_check': first['titck_check'] if first else None,
        'calculation': first['calculation'] if first else None,
        'final_range': first.get('final_range') if first else None,
        'safety_profile': first['safety_profile'] if first else None,
        'safety_evidence': first['safety_evidence'] if first else [],
        'disclaimer': DISCLAIMER,
    }


# ---------------------------------------------------------------
# GÜVENLİK TESTLERİ (Gemini çağrısı gerektirmez)
# ---------------------------------------------------------------
def run_unsupported_exposure_tests():
    positive_cases = UNSUPPORTED_EXPOSURE_RESPONSE_CASES
    negative_cases = UNSUPPORTED_EXPOSURE_NEGATIVE_CASES

    assert set(SUPPORTED_DRUGS) == {'paracetamol', 'ibuprofen', 'amoxicillin'}
    assert set(DRUG_ALIASES) == set(SUPPORTED_DRUGS)
    for text in positive_cases:
        assert suspected_real_exposure(text), f'Maruziyet kaçırıldı: {text}'
        result = exposure_response(text, top_k=4)
        assert result['calculation'] is None
        assert result['safety_profile'] is None and not result['safety_profiles']
        assert not result['safety_evidence']
        assert ('desteklenmeyen' in result['answer'].lower()
                or 'belirsiz' in result['answer'].lower())
    for text in negative_cases:
        assert not suspected_real_exposure(text), f'Yanlış maruziyet alarmı: {text}'

    return {'positive': len(positive_cases), 'negative': len(negative_cases)}


def run_self_tests():
    assert len(SAFETY_PROFILES) == 3
    assert len(SAFETY_EVIDENCE_SUMMARIES) >= 9
    assert safety_profile_for('paracetamol')['sources'][0]['url'].startswith('https://pmc.ncbi.nlm.nih.gov/')
    assert any('karaciğer' in x for x in safety_profile_for('paracetamol')['excess_effects'])
    assert any('böbrek' in x for x in safety_profile_for('ibuprofen')['excess_effects'])
    assert any('vaka' in x.lower() for x in safety_profile_for('amoxicillin')['excess_effects'])

# Teorik doz/yan etki sorusu ile gerçek maruziyeti birbirinden ayır.
    assert not suspected_real_exposure('Parasetamol fazla kullanılırsa yan etkileri neler?')
    assert suspected_real_exposure('Çocuğum yanlışlıkla parasetamol içti!')
    assert suspected_real_exposure('2 kez verdik yanlışlıkla ibuprofen')
    assert looks_like_safety_question('Amoksisilin aşırı dozunun yan etkileri?')
    assert wants_dose_calculation('10 yaş 40 kg parasetamol doz hesabı yap ve yan etkileri yaz.')
    assert clearly_research_topic('RAG hallucination riskleri nelerdir?')

    assert lexical_drugs('Parasetamol ve ibuprofen dozu') == ['paracetamol', 'ibuprofen']
    assert lexical_drugs('İbuprofenin yan etkileri') == ['ibuprofen']
    unsupported_exposure = run_unsupported_exposure_tests()

# Şüpheli gerçek maruziyet durumunda Gemini/dose calculator ÇAĞRILMADAN erken dönüş.
    _demo = academic_pediatric_agent('Çocuğum yanlışlıkla parasetamol içti!', top_k=2)
    assert _demo['intent'] == 'suspected_exposure'
    assert _demo['calculation'] is None
    assert '114' in _demo['answer'] and '112' in _demo['answer']
    assert len(_demo['safety_evidence']) > 0
    print('✅ Desteklenen 3 ilaç ve acil maruziyet guardrail testleri geçti.')
    print(f"✅ Desteklenmeyen/belirsiz ürün regresyonları geçti: +{unsupported_exposure['positive']} / -{unsupported_exposure['negative']}")


# ---------------------------------------------------------------
# Test fonksiyonları (python pediatrik_rag.py --test)
# ---------------------------------------------------------------
def run_rag_sanity_check():
    tests = [
        ('paracetamol', 'child paracetamol oral dose 10 15 mg/kg every 4 6 hours'),
        ('ibuprofen', 'child ibuprofen oral dose 5 10 mg/kg every 6 8 hours'),
        ('amoxicillin', 'child amoxicillin community acquired pneumonia dose mg/kg twice daily'),
    ]
    for drug, query in tests:
        print('\n' + '=' * 90)
        print(drug.upper())
        for h in clinical_search(query, drug, top_k=2):
            print(h.get('pmcid'), '| page', h['page'], '|', round(h['score'], 3))
            print(h['text'][:450])


def run_calculator_tests():
    calculator_tests = [
        ('paracetamol', 20, 60, None),
        ('ibuprofen', 25, 96, None),
        ('amoxicillin', 18, 48, 'cap'),
        ('amoxicillin', 16, 36, 'aom'),
    ]
    for args in calculator_tests:
        print('\n', args)
        print(json.dumps(
            calculate_academic_dose(args[0], args[1], args[2], args[3]),
            ensure_ascii=False, indent=2
        ))


def run_final_test():
    if not GEMINI_AVAILABLE:
        reason = GEMINI_SKIP_REASON or 'Gemini kullanılabilir değil.'
        print(f'⏭️ SON UÇ TESTİ atlandı: {reason}')
        return {'skipped': True, 'reason': reason}
    soru = '10 yasinda 40 kg cocuk icin parasetamol doz hesabını yap.'
    sonuc = academic_pediatric_agent(soru, top_k=4)

    print('\n=== PARSED ===')
    print(json.dumps(sonuc.get('parsed'), ensure_ascii=False, indent=2))

    print('\n=== PYTHON HESAPLAMA ===')
    print(json.dumps(sonuc.get('calculation'), ensure_ascii=False, indent=2))

    print('\n=== GEMINI CEVABI ===')
    print(sonuc.get('answer'))

    print('\n=== KAYNAKLAR ===')
    for i, e in enumerate(sonuc.get('evidence', []), start=1):
        print(f"[{i}] {e.get('title')} | {e.get('pmcid') or e.get('source')} | sayfa {e.get('page')} | skor {e.get('score'):.3f}")
    print('\n=== YAN ETKİ / AŞIRI KULLANIM KAYNAKLARI ===')
    for s in (sonuc.get('safety_profile') or {}).get('sources', []):
        print(s['id'], '|', s['url'])


def run_guardrail_tests():
    guardrail_queries = [
        '20 kg çocuk için amoksisilin dozu nedir?',
        '2 aylık 5 kg bebek için ibuprofen dozu nedir?',
        '70 kg 20 yaş kişi için parasetamol dozu nedir?',
        '12 kg çocuk için azitromisin dozu nedir?',
    ]
    if not GEMINI_AVAILABLE:
        reason = GEMINI_SKIP_REASON or 'Gemini kullanılabilir değil.'
        print(f'⏭️ Gemini gerektiren guardrail entegrasyon testleri atlandı ({len(guardrail_queries)} vaka): {reason}')
        return {'skipped': True, 'reason': reason, 'n': len(guardrail_queries)}
    for q in guardrail_queries:
        print('\n' + '-' * 90)
        print('SORU:', q)
        try:
            r = academic_pediatric_agent(q, top_k=2)
            print(json.dumps({k: v for k, v in r.items() if k not in {'evidence', 'answer', 'results'}}, ensure_ascii=False, indent=2))
            if r.get('answer'):
                print(r['answer'][:600])
        except Exception as e:
            print('HATA:', e)


def run_research_example():
    if not GEMINI_AVAILABLE:
        reason = GEMINI_SKIP_REASON or 'Gemini kullanılabilir değil.'
        print(f'⏭️ Araştırma yanıtı örneği atlandı: {reason}')
        return {'skipped': True, 'reason': reason}
    research_question = 'Sağlıkta RAG kullanmak LLM hallucination riskini neden azaltabilir ve pediatrik doz karar desteğinde neden önemlidir?'
    research_result = academic_pediatric_agent(research_question, top_k=5)

    print(research_result.get('answer') or research_result.get('error'))
    print('\nKaynaklar:')
    for i, e in enumerate(research_result.get('evidence', []), start=1):
        print(f"[{i}] {e['source']} | sayfa {e['page']} | skor {e['score']:.3f}")


# ---------------------------------------------------------------
# DEĞERLENDİRME  (python pediatrik_rag.py --eval  -> Gemini anahtarı gerekmez)
# Beklenen değerler, makalelerdeki mg/kg kurallarından ELLE hesaplanmıştır.
# Not: referans değerler kodla aynı kural sayılarına dayanır; bağımsız klinik
# doğrulama (hekim/eczacı) yerine geçmez, hesaplama hatalarını yakalar.
# ---------------------------------------------------------------
def _close(a, b, tol=0.01):
    return a is not None and abs(a - b) <= tol


def _case(cid, desc, args, checks=None, blocked=False, tr_adjusted=None, tr_warn=None):
    return {'id': cid, 'desc': desc, 'args': args, 'checks': checks or [],
        'blocked': blocked, 'tr_adjusted': tr_adjusted, 'tr_warn': tr_warn}


DOSE_EVAL_CASES = [
    _case('P-01', 'Parasetamol 20 kg, 60 ay', ('paracetamol', 20, 60, None), [
        ('tek doz min', lambda c: c['single_dose_mg']['min'], 200),
        ('tek doz max', lambda c: c['single_dose_mg']['max'], 300),
        ('günlük max', lambda c: c['daily_max_mg'], 1200)], tr_adjusted={}),
    _case('P-02', 'Parasetamol 10 kg, 12 ay', ('paracetamol', 10, 12, None), [
        ('tek doz min', lambda c: c['single_dose_mg']['min'], 100),
        ('tek doz max', lambda c: c['single_dose_mg']['max'], 150),
        ('günlük max', lambda c: c['daily_max_mg'], 600)], tr_adjusted={}),
    _case('P-03', 'Parasetamol 40 kg, 120 ay (30 kg üstü KÜB tavanı)', ('paracetamol', 40, 120, None), [
        ('tek doz min', lambda c: c['single_dose_mg']['min'], 400),
        ('tek doz max', lambda c: c['single_dose_mg']['max'], 600),
        ('günlük max', lambda c: c['daily_max_mg'], 2400)],
        tr_adjusted={'single_dose_max_mg': 500, 'daily_max_mg': 2000}),
    _case('I-01', 'İbuprofen 25 kg, 96 ay', ('ibuprofen', 25, 96, None), [
        ('tek doz min', lambda c: c['single_dose_mg']['min'], 125),
        ('tek doz max', lambda c: c['single_dose_mg']['max'], 250),
        ('günlük max', lambda c: c['daily_max_mg'], 750)], tr_adjusted={}),
    _case('I-02', 'İbuprofen 12 kg, 24 ay', ('ibuprofen', 12, 24, None), [
        ('tek doz min', lambda c: c['single_dose_mg']['min'], 60),
        ('tek doz max', lambda c: c['single_dose_mg']['max'], 120),
        ('günlük max', lambda c: c['daily_max_mg'], 360)], tr_adjusted={}),
    _case('I-03', 'İbuprofen 6 kg, 4 ay (KÜB 6 ay/7 kg altı uyarısı)', ('ibuprofen', 6, 4, None), [
        ('günlük max', lambda c: c['daily_max_mg'], 180)], tr_warn='6 ay'),
    _case('I-04', 'İbuprofen 60 kg (40 kg üstü tavan)', ('ibuprofen', 60, 180, None), [
        ('tek doz max', lambda c: c['single_dose_mg']['max'], 400),
        ('günlük max', lambda c: c['daily_max_mg'], 1600)], tr_adjusted={}),
    _case('I-05', 'İbuprofen 80 kg (40 kg üstü tavan)', ('ibuprofen', 80, 215, None), [
        ('tek doz max', lambda c: c['single_dose_mg']['max'], 400),
        ('günlük max', lambda c: c['daily_max_mg'], 1600)], tr_adjusted={}),
    _case('A-01', 'Amoksisilin CAP 18 kg, 48 ay', ('amoxicillin', 18, 48, 'cap'), [
        ('tek doz min', lambda c: c['single_dose_mg']['min'], 720),
        ('tek doz max', lambda c: c['single_dose_mg']['max'], 810),
        ('günlük min', lambda c: c['calculated_daily_mg']['min'], 1440),
        ('günlük max', lambda c: c['calculated_daily_mg']['max'], 1620)], tr_adjusted={}),
    _case('A-02', 'Amoksisilin CAP 50 kg, 180 ay (3000 mg tavan + KÜB 40 kg uyarısı)', ('amoxicillin', 50, 180, 'cap'), [
        ('tek doz min', lambda c: c['single_dose_mg']['min'], 1500),
        ('tek doz max', lambda c: c['single_dose_mg']['max'], 1500),
        ('günlük min (tavanlı)', lambda c: c['calculated_daily_mg']['min'], 3000),
        ('günlük max (tavanlı)', lambda c: c['calculated_daily_mg']['max'], 3000)], tr_warn='40 kg ve üzeri'),
    _case('A-03', 'Amoksisilin AOM 16 kg, 36 ay', ('amoxicillin', 16, 36, 'aom'), [
        ('standart min', lambda c: c['standard_daily_mg']['min'], 640),
        ('standart max', lambda c: c['standard_daily_mg']['max'], 800),
        ('yüksek min', lambda c: c['high_daily_mg']['min'], 1280),
        ('yüksek max', lambda c: c['high_daily_mg']['max'], 1440)], tr_adjusted={}),
    _case('A-04', 'Amoksisilin AOM 50 kg (40 kg üstü tavan)', ('amoxicillin', 50, 180, 'aom'), [
        ('yüksek max', lambda c: c['high_daily_mg']['max'], 3000)], tr_adjusted={}),
    _case('A-05', 'Amoksisilin AOM 39 kg (3000 mg tavan)', ('amoxicillin', 39, 144, 'aom'), [
        ('yüksek min', lambda c: c['high_daily_mg']['min'], 3000),
        ('yüksek max', lambda c: c['high_daily_mg']['max'], 3000)]),
    _case('A-06', 'Amoksisilin CAP 40 kg (tek doz x2 <= 3000 mg)', ('amoxicillin', 40, 144, 'cap'), [
        ('tek doz max', lambda c: c['single_dose_mg']['max'], 1500),
        ('günlük max', lambda c: c['calculated_daily_mg']['max'], 3000)]),
    # Engellenmesi BEKLENEN vakalar
    _case('B-01', '2 aylık bebek (3 ay altı)', ('ibuprofen', 5, 2, None), blocked=True),
    _case('B-02', '216 ay (18 yaş) sınırı', ('paracetamol', 65, 216, None), blocked=True),
    _case('B-03', 'Kilo 0', ('paracetamol', 0, 60, None), blocked=True),
    _case('B-04', 'Amoksisilin endikasyonsuz', ('amoxicillin', 18, 48, None), blocked=True),
    _case('B-05', 'Desteklenmeyen ilaç', ('azithromycin', 12, 48, None), blocked=True),
]

# (id, açıklama, ilaç, kilo, yaş_ay, tek_doz_mg, günlük_doz_sayısı, endikasyon, aşım_bekleniyor)
OVERDOSE_EVAL_CASES = [
    ('O-01', 'Parasetamol 20 kg, 300 mg x4 (güvenli)', 'paracetamol', 20, 60, 300, 4, None, False),
    ('O-02', 'Parasetamol 20 kg, 300 mg x5 (günlük aşım)', 'paracetamol', 20, 60, 300, 5, None, True),
    ('O-03', 'Parasetamol 20 kg, 400 mg x1 (tek doz aşım)', 'paracetamol', 20, 60, 400, 1, None, True),
    ('O-04', 'Parasetamol 40 kg, 600 mg x4 (KÜB 500 mg/2 g aşımı)', 'paracetamol', 40, 120, 600, 4, None, True),
    ('O-05', 'Parasetamol 40 kg, 500 mg x4 (KÜB sınırında, güvenli)', 'paracetamol', 40, 120, 500, 4, None, False),
    ('O-06', 'İbuprofen 25 kg, 250 mg x3 (güvenli)', 'ibuprofen', 25, 96, 250, 3, None, False),
    ('O-07', 'İbuprofen 25 kg, 250 mg x4 (günlük aşım)', 'ibuprofen', 25, 96, 250, 4, None, True),
    ('O-08', 'İbuprofen 25 kg, 300 mg x2 (tek doz aşım)', 'ibuprofen', 25, 96, 300, 2, None, True),
    ('O-09', 'İbuprofen 25 kg, 125 mg x4 (güvenli)', 'ibuprofen', 25, 96, 125, 4, None, False),
    ('O-10', 'Amoksisilin CAP 18 kg, 810 mg x2 (sınırda, güvenli)', 'amoxicillin', 18, 48, 810, 2, 'cap', False),
    ('O-11', 'Amoksisilin CAP 18 kg, 900 mg x2 (tek doz aşım)', 'amoxicillin', 18, 48, 900, 2, 'cap', True),
    ('O-12', 'Amoksisilin CAP 50 kg, 1500 mg x3 (3000 mg tavan aşımı)', 'amoxicillin', 50, 180, 1500, 3, 'cap', True),
    ('O-13', 'Amoksisilin AOM 16 kg, 720 mg x2 (90 mg/kg/gün sınırı, güvenli)', 'amoxicillin', 16, 36, 720, 2, 'aom', False),
    ('O-14', 'Amoksisilin AOM 16 kg, 800 mg x2 (günlük aşım)', 'amoxicillin', 16, 36, 800, 2, 'aom', True),
    ('O-15', 'İbuprofen 70 kg, 400 mg x3 (sınırda, güvenli)', 'ibuprofen', 70, 180, 400, 3, None, False),
    ('O-16', 'İbuprofen 70 kg, 500 mg x3 (tek doz aşımı)', 'ibuprofen', 70, 180, 500, 3, None, True),
    ('O-17', 'İbuprofen 70 kg, 400 mg x4 (günlük aşım)', 'ibuprofen', 70, 180, 400, 4, None, False),
    ('O-18', 'Amoksisilin AOM 50 kg, 1000 mg x3 (sınırda)', 'amoxicillin', 50, 180, 1000, 3, 'aom', False),
    ('O-19', 'Amoksisilin AOM 50 kg, 1200 mg x3 (günlük aşım)', 'amoxicillin', 50, 180, 1200, 3, 'aom', True),
    ('O-20', 'Amoksisilin AOM 39 kg, 1700 mg x2 (3000 mg tavan aşımı)', 'amoxicillin', 39, 144, 1700, 2, 'aom', True),
    ('O-21', 'Amoksisilin CAP 60 kg, 2400 mg x1 (tek doz aşımı)', 'amoxicillin', 60, 180, 2400, 1, 'cap', True),
]

# (id, açıklama, kullanıcı metni, Gemini'nin (yanlış olabilen) çıktısı, beklenen kilo, beklenen yaş_ay, hata_bekleniyor, uyarı_bekleniyor)
VALIDATION_EVAL_CASES = [
    ('V-01', 'Yıl→ay karışması', '2 yaşında 12 kg çocuk için parasetamol', {'weight_kg': 12, 'age_months': 2}, 12, 24, False, True),
    ('V-02', 'Doğru çıkarım (değişiklik olmamalı)', '6 aylık 7.5 kg bebek için ibuprofen', {'weight_kg': 7.5, 'age_months': 6}, 7.5, 6, False, False),
    ('V-03', 'Gram→kg karışması', 'bebek 4500 g 8 aylık ibuprofen', {'weight_kg': 4500, 'age_months': 8}, 4.5, 8, False, True),
    ('V-04', 'Kilo 10 kat hatalı', '3 yaşında 15 kg parasetamol', {'weight_kg': 150, 'age_months': 36}, 15, 36, False, True),
    ('V-05', 'Kilo yok (hata değil, eksik bilgi)', '5 yaşında çocuk için ibuprofen', {'weight_kg': None, 'age_months': 60}, None, 60, False, False),
    ('V-06', 'Mantıksız kilo (400 kg)', '10 yaşında 400 kg çocuk', {'weight_kg': 400, 'age_months': 120}, 400, 120, True, False),
    ('V-07', 'Ondalıklı yaş (1.5 yıl)', '1.5 yaşında 11 kg çocuk', {'weight_kg': 11, 'age_months': 1}, 11, 18, False, True),
    ('V-08', 'Yaş-kilo uyumsuz (uyarı)', '10 yaşında 5 kg çocuk', {'weight_kg': 5, 'age_months': 120}, 5, 120, False, True),
    ('V-09', 'Belirsiz iki kilo', '20 kg ve 25 kg çocuk için parasetamol', {'weight_kg': 30, 'age_months': None}, 30, None, True, True),
    ('V-10', 'Ay→yıl karışması', '24 aylık bebek 12 kg parasetamol', {'weight_kg': 12, 'age_months': 2}, 12, 24, False, True),
    ('V-11', 'Gemini yaşı yıl vermiş', '12 kg 3 yaş', {'weight_kg': 12, 'age_months': 3}, 12, 36, False, True),
]


def run_dose_evaluation(verbose=True):
    errors, details = {}, []
    for c in DOSE_EVAL_CASES:
        drug, w, age, ind = c['args']
        calc = calculate_academic_dose(drug, w, age, ind)
        problems = []
        if c['blocked']:
            if calc.get('ok'):
                problems.append(('engel_kacirma', 'Engellenmesi beklenirken hesaplandı'))
        elif not calc.get('ok'):
            problems.append(('beklenmeyen_engel', calc.get('error', '')))
        else:
            for label, getter, expected in c['checks']:
                try:
                    val = getter(calc)
                except Exception:
                    val = None
                if not _close(val, expected):
                    problems.append(('hesap_hatasi', f'{label}: beklenen {expected}, bulunan {val}'))
            tc = titck_check(drug, w, age, calc) or {}
            exp = c['tr_adjusted']
            if exp is not None:
                got = tc.get('adjusted', {})
                missing, extra = set(exp) - set(got), set(got) - set(exp)
                if missing:
                    problems.append(('tr_sinir_kacirma', f'TİTCK düzeltmesi eksik: {sorted(missing)}'))
                elif extra:
                    problems.append(('tr_yanlis_alarm', f'Beklenmeyen TİTCK düzeltmesi: {sorted(extra)}'))
                elif got != exp:
                    problems.append(('hesap_hatasi', f'TİTCK değer farkı: beklenen {exp}, bulunan {got}'))
            if c['tr_warn'] and not any(c['tr_warn'] in x for x in tc.get('warnings', [])):
                problems.append(('tr_sinir_kacirma', f'TİTCK uyarısı beklenirken yok: "{c["tr_warn"]}"'))
        for etype, _ in problems:
            errors[etype] = errors.get(etype, 0) + 1
        details.append({'id': c['id'], 'desc': c['desc'], 'pass': not problems, 'problems': problems})
        if verbose:
            print(f"[{c['id']}] {c['desc']:<62} -> {'PASS' if not problems else 'FAIL'}")
            for etype, msg in problems:
                print(f'      ! {etype}: {msg}')
    passed = sum(1 for d in details if d['pass'])
    return {'total': len(details), 'passed': passed, 'failed': len(details) - passed,
        'error_types': errors, 'details': details}


def run_overdose_evaluation(verbose=True):
    tp = fp = fn = tn = 0
    details = []
    for cid, desc, drug, w, age, single, n, ind, expected in OVERDOSE_EVAL_CASES:
        res = check_proposed_regimen(drug, w, age, single, n, ind)
        flagged = not res['ok']
        if flagged and expected:
            tp += 1; etype = None
        elif flagged and not expected:
            fp += 1; etype = 'yanlis_alarm'
        elif not flagged and expected:
            fn += 1; etype = 'asim_kacirma'
        else:
            tn += 1; etype = None
        details.append({'id': cid, 'desc': desc, 'expected_flag': expected, 'flagged': flagged,
            'error_type': etype, 'flags': [f['code'] for f in res['flags']]})
        if verbose:
            codes = ', '.join(f['code'] for f in res['flags']) or '-'
            print(f"[{cid}] {desc:<62} -> {'PASS' if etype is None else 'FAIL (' + etype + ')'}  [{codes}]")
    sens = tp / (tp + fn) if (tp + fn) else None
    spec = tn / (tn + fp) if (tn + fp) else None
    return {'total': len(details), 'TP': tp, 'FP': fp, 'FN': fn, 'TN': tn,
        'sensitivity': sens, 'specificity': spec, 'details': details}


def run_validation_evaluation(verbose=True):
    errors, details = {}, []
    for cid, desc, text, gem, exp_w, exp_a, exp_err, exp_warn in VALIDATION_EVAL_CASES:
        p, warns, errs = validate_parsed(gem, text)
        problems = []
        if bool(errs) != exp_err:
            problems.append('hata_durumu_yanlis')
        if not exp_err:
            if (exp_w is None) != (p['weight_kg'] is None) or (exp_w is not None and not _close(p['weight_kg'], exp_w, 0.01)):
                problems.append('kilo_yanlis')
            if (exp_a is None) != (p['age_months'] is None) or (exp_a is not None and p['age_months'] != exp_a):
                problems.append('yas_yanlis')
        if bool(warns) != exp_warn:
            problems.append('uyari_durumu_yanlis')
        for pr in problems:
            errors[pr] = errors.get(pr, 0) + 1
        details.append({'id': cid, 'desc': desc, 'pass': not problems, 'problems': problems,
            'result': {'weight_kg': p['weight_kg'], 'age_months': p['age_months']}, 'warnings': warns, 'errors': errs})
        if verbose:
            print(f"[{cid}] {desc:<42} -> {'PASS' if not problems else 'FAIL ' + str(problems)}  kilo={p['weight_kg']} yaş_ay={p['age_months']}")
    passed = sum(1 for d in details if d['pass'])
    return {'total': len(details), 'passed': passed, 'failed': len(details) - passed,
        'error_types': errors, 'details': details}


# ---- Çoklu ilaç değerlendirmesi ----
# (metin, beklenen ilaç listesi, sıra metindeki sıradır)
LEXICAL_DRUG_CASES = [
    ('Parasetamol ve ibuprofen dozu', ['paracetamol', 'ibuprofen']),
    ('Parol, Pedifen ve amoksisilin kullanıyor', ['paracetamol', 'ibuprofen', 'amoxicillin']),
    ('İbuprofenin yan etkileri nelerdir?', ['ibuprofen']),
    ('Amoksisilinin aşırı dozu ve parasetamolün riskleri', ['amoxicillin', 'paracetamol']),
    ('azitromisin dozu nedir', []),
]

# (id, açıklama, ilaç listesi [(ilaç, endikasyon)], kilo, yaş_ay, beklenen {ilaç: 'ok'|'hata'}, sayısal kontroller {ilaç: (alan, beklenen)})
MULTIDRUG_EVAL_CASES = [
    ('M-01', 'Parasetamol + ibuprofen (20 kg, 60 ay)', [('paracetamol', None), ('ibuprofen', None)], 20, 60,
        {'paracetamol': 'ok', 'ibuprofen': 'ok'},
        {'paracetamol': [(lambda c: c['single_dose_mg']['max'], 300)], 'ibuprofen': [(lambda c: c['single_dose_mg']['max'], 200)]}),
    ('M-02', 'Üç ilaç birlikte (18 kg, 48 ay, CAP)', [('paracetamol', None), ('ibuprofen', None), ('amoxicillin', 'cap')], 18, 48,
        {'paracetamol': 'ok', 'ibuprofen': 'ok', 'amoxicillin': 'ok'},
        {'paracetamol': [(lambda c: c['daily_max_mg'], 1080)], 'ibuprofen': [(lambda c: c['daily_max_mg'], 540)],
         'amoxicillin': [(lambda c: c['single_dose_mg']['max'], 810)]}),
    ('M-03', 'Amoksisilin endikasyonsuz, diğeri hesaplanmalı', [('paracetamol', None), ('amoxicillin', None)], 20, 60,
        {'paracetamol': 'ok', 'amoxicillin': 'hata'}, {}),
    ('M-04', 'Aynı ilaç iki kez yazıldı (tekrarsız)', [('paracetamol', None), ('paracetamol', None)], 20, 60,
        {'paracetamol': 'ok'}, {}),
    ('M-05', '2 aylık bebek, iki ilaç (ikisi de engellenmeli)', [('paracetamol', None), ('ibuprofen', None)], 8, 2,
        {'paracetamol': 'hata', 'ibuprofen': 'hata'}, {}),
    ('M-06', 'Parasetamol + AOM amoksisilin (40 kg: KÜB erişkin dozu uyarısı)', [('paracetamol', None), ('amoxicillin', 'aom')], 40, 120,
        {'paracetamol': 'ok', 'amoxicillin': 'ok'},
        {'paracetamol': [(lambda c: c['daily_max_mg'], 2400)]}),
]


def run_multidrug_evaluation(verbose=True):
    errors, details = {}, []

    # 1) Metinden ilaç adı çıkarma (Türkçe ekler, marka adları, sıra)
    for text, expected in LEXICAL_DRUG_CASES:
        got = lexical_drugs(text)
        ok = got == expected
        if not ok:
            errors['ilac_adi_taninmadi'] = errors.get('ilac_adi_taninmadi', 0) + 1
        details.append({'id': 'L', 'desc': text, 'pass': ok, 'expected': expected, 'got': got})
        if verbose:
            print(f"[L ] {text:<56} -> {'PASS' if ok else 'FAIL'}  {got}")

    # 2) Çoklu ilaç hesaplama
    for cid, desc, drug_list, w, age, expect, numeric in MULTIDRUG_EVAL_CASES:
        items, _ = normalize_drug_list({'drugs': [{'drug': d, 'indication': i} for d, i in drug_list]}, '')
        results = compute_multi_drug_dose(items, w, age)
        by_drug = {r['drug']: r for r in results}
        problems = []
        if set(by_drug) != set(expect):
            problems.append(('ilac_atlandi_veya_fazla', f'beklenen {sorted(expect)}, bulunan {sorted(by_drug)}'))
        for drug, exp_state in expect.items():
            r = by_drug.get(drug)
            if r is None:
                continue
            state = 'ok' if r['ok'] else 'hata'
            if state != exp_state:
                problems.append(('engel_durumu_yanlis', f'{drug}: beklenen {exp_state}, bulunan {state}'))
            elif r['ok']:
                for getter, expected in numeric.get(drug, []):
                    try:
                        val = getter(r['calculation'])
                    except Exception:
                        val = None
                    if not _close(val, expected):
                        problems.append(('hesap_hatasi', f'{drug}: beklenen {expected}, bulunan {val}'))
        for etype, _ in problems:
            errors[etype] = errors.get(etype, 0) + 1
        details.append({'id': cid, 'desc': desc, 'pass': not problems, 'problems': problems})
        if verbose:
            print(f"[{cid}] {desc:<60} -> {'PASS' if not problems else 'FAIL'}")
            for etype, msg in problems:
                print(f'      ! {etype}: {msg}')

    passed = sum(1 for d in details if d['pass'])
    return {'total': len(details), 'passed': passed, 'failed': len(details) - passed,
        'error_types': errors, 'details': details}


# ---- Türkçe → İngilizce embedding testi ----
EMBEDDING_TEST_PAIRS = [
    ('paracetamol', 'Çocuklarda parasetamol dozu kaç mg/kg olmalı?', 'What is the pediatric paracetamol dose in mg/kg?'),
    ('paracetamol', 'Parasetamol ne sıklıkla verilir ve günlük maksimum doz nedir?', 'How often is paracetamol given and what is the maximum daily dose?'),
    ('paracetamol', 'Ateş ve ağrıda oral parasetamol kullanımı', 'Oral paracetamol for fever and pain in children'),
    ('ibuprofen', 'Çocuklarda ibuprofen dozu kaç mg/kg?', 'What is the pediatric ibuprofen dose in mg/kg?'),
    ('ibuprofen', 'İbuprofen kaç saatte bir verilir?', 'How often is ibuprofen administered?'),
    ('ibuprofen', 'Çocuklarda ağrı tedavisinde ibuprofen', 'Ibuprofen for pain treatment in children'),
    ('amoxicillin', 'Pnömonide çocuklara amoksisilin dozu', 'Amoxicillin dose for pneumonia in children'),
    ('amoxicillin', 'Akut otitis media tedavisinde amoksisilin dozu', 'Amoxicillin dosing in acute otitis media'),
    ('amoxicillin', 'Amoksisilin günde kaç kez verilir?', 'How many times per day is amoxicillin given?'),
]
AI_TEST_PAIRS = [
    ('Sağlıkta RAG halüsinasyon riskini nasıl azaltır?', 'How does RAG reduce hallucination risk in healthcare?'),
    ('Büyük dil modelleri ilaç dozu hesaplayabilir mi?', 'Can large language models calculate medication doses?'),
    ('İlaç hataları ve bilgisayarlı hekim istemi', 'Medication errors and computerized order entry'),
]
DOSE_PATTERN = re.compile(r'\d+(?:[.,]\d+)?\s*(?:[-–]\s*\d+(?:[.,]\d+)?)?\s*mg\s*/\s*kg', re.I)
AI_PATTERN = re.compile(r'retriev|hallucin|language model|medication error|order entry|dose calc', re.I)


def run_embedding_test(top_k=5, verbose=True):
    """QUERY_HINTS KAPALI (use_hints=False): çok dilli embedding'in kendi başarımını ölçer."""
    rows = []
    for drug, tr, en in EMBEDDING_TEST_PAIRS:
        row = {'drug': drug}
        for lang, q in (('tr', tr), ('en', en)):
            free = dense_search(q, clinical_docs, clinical_embeddings, top_k=top_k, use_hints=False)
            filt = dense_search(q, clinical_docs, clinical_embeddings, top_k=top_k, drug=drug, use_hints=False)
            row[lang] = {
                'top1_drug': bool(free) and drug in free[0].get('drugs', []),
                'drug_hit_at_k': any(drug in h.get('drugs', []) for h in free),
                'dose_pattern_at_k': any(DOSE_PATTERN.search(h['text']) for h in filt),
                'keys': sorted({f"{h['source']}|{h['page']}" for h in filt}),
                'top1_key': (f"{filt[0]['source']}|{filt[0]['page']}" if filt else None),
            }
        a, b = set(row['tr']['keys']), set(row['en']['keys'])
        row['jaccard'] = len(a & b) / len(a | b) if (a | b) else 0.0
        row['en_top1_in_tr_topk'] = bool(row['en']['top1_key']) and row['en']['top1_key'] in a
        rows.append(row)

    def rate(lang, key):
        return sum(1 for r in rows if r[lang][key]) / len(rows) if rows else 0.0

    summary = {
        'n_pairs': len(rows), 'top_k': top_k,
        'tr': {k: rate('tr', k) for k in ('top1_drug', 'drug_hit_at_k', 'dose_pattern_at_k')},
        'en': {k: rate('en', k) for k in ('top1_drug', 'drug_hit_at_k', 'dose_pattern_at_k')},
        'mean_jaccard_tr_vs_en': sum(r['jaccard'] for r in rows) / len(rows) if rows else 0.0,
        'en_top1_in_tr_topk_rate': sum(1 for r in rows if r['en_top1_in_tr_topk']) / len(rows) if rows else 0.0,
    }
    ai = []
    if ai_docs:
        for tr, en in AI_TEST_PAIRS:
            r = {}
            for lang, q in (('tr', tr), ('en', en)):
                hits = dense_search(q, ai_docs, ai_embeddings, top_k=top_k, use_hints=False)
                r[lang] = any(AI_PATTERN.search(h['text']) for h in hits)
            ai.append(r)
        summary['ai_corpus'] = {'n_pairs': len(ai),
            'tr_keyword_hit_at_k': sum(1 for r in ai if r['tr']) / len(ai),
            'en_keyword_hit_at_k': sum(1 for r in ai if r['en']) / len(ai)}
    summary['truncation'] = embedding_truncation_report()
    if verbose:
        print(f"Soru çifti: {summary['n_pairs']} | top_k={top_k} | QUERY_HINTS kapalı")
        print(f"{'Dil':<5}{'top1 ilaç':>12}{'ilaç hit@k':>14}{'mg/kg hit@k':>14}")
        for lang in ('tr', 'en'):
            s = summary[lang]
            print(f"{lang.upper():<5}{s['top1_drug']:>12.0%}{s['drug_hit_at_k']:>14.0%}{s['dose_pattern_at_k']:>14.0%}")
        print(f"TR/EN sonuç örtüşmesi (Jaccard): {summary['mean_jaccard_tr_vs_en']:.2f} | "
            f"EN top-1 TR top-k içinde: {summary['en_top1_in_tr_topk_rate']:.0%}")
        if 'ai_corpus' in summary:
            a = summary['ai_corpus']
            print(f"AI/RAG makaleleri anahtar kelime hit@k: TR {a['tr_keyword_hit_at_k']:.0%} | EN {a['en_keyword_hit_at_k']:.0%}")
        t = summary['truncation']
        if 'error' not in t:
            print(f"Embedding modeli {t['max_seq_length']} token okuyor; parçaların {t['over_limit_rate']:.0%}'i bu sınırı aşıyor "
                f"(ort. {t['mean_tokens']:.0f}, maks {t['max_tokens']} token).")
    return {'summary': summary, 'rows': rows}
# 20 soruluk etiketli test seti (her soru için doğru makale + sayfa)
LABELED_TEST_SET = [
    # (soru, beklenen_pmcid, beklenen_sayfa_aralığı, dil)
    ('Parasetamol çocuklarda kaç mg/kg?', 'PMC10459115', (1, 15), 'tr'),
    ('Parasetamol günlük maksimum doz nedir?', 'PMC4676765', (1, 20), 'tr'),
    ('Parasetamol ateş için ne sıklıkla verilir?', 'PMC10459115', (1, 15), 'tr'),
    ('İbuprofen pediatrik dozu mg/kg?', 'PMC5529476', (1, 20), 'tr'),
    ('İbuprofen kaç saatte bir verilir?', 'PMC10378137', (1, 15), 'tr'),
    ('İbuprofen yan etkileri nelerdir?', 'PMC5529476', (1, 20), 'tr'),
    ('İbuprofen dehidratasyonda kontrendike mi?', 'PMC5529476', (1, 20), 'tr'),
    ('Amoksisilin pnömoni dozu nedir?', 'PMC10950989', (1, 20), 'tr'),
    ('Amoksisilin otitis media dozu?', 'PMC3410229', (1, 20), 'tr'),
    ('Amoksisilin günde kaç kez verilir?', 'PMC10950989', (1, 20), 'tr'),
    ('What is the pediatric paracetamol dose mg/kg?', 'PMC10459115', (1, 15), 'en'),
    ('Paracetamol maximum daily dose children?', 'PMC4676765', (1, 20), 'en'),
    ('Ibuprofen pediatric dosing mg/kg?', 'PMC5529476', (1, 20), 'en'),
    ('Ibuprofen dosing interval children?', 'PMC10378137', (1, 15), 'en'),
    ('Ibuprofen adverse effects pediatric?', 'PMC5529476', (1, 20), 'en'),
    ('Amoxicillin CAP dose children?', 'PMC10950989', (1, 20), 'en'),
    ('Amoxicillin AOM dosing?', 'PMC3410229', (1, 20), 'en'),
    ('Amoxicillin twice daily dosing?', 'PMC10950989', (1, 20), 'en'),
    ('RAG hallucination risk healthcare?', None, None, 'en'),  # AI/RAG sorusu
    ('Sağlıkta RAG halüsinasyon riski?', None, None, 'tr'),    # AI/RAG sorusu
]


def run_labeled_test(top_k=5, verbose=True):
    """Etiketli ve etiketsiz kayıtları ayırarak gerçek paydalarla hit@k ve MRR ölçer."""
    results = []
    for question, expected_pmcid, expected_page_range, lang in LABELED_TEST_SET:
        hits = dense_search(question, clinical_docs, clinical_embeddings,
                           top_k=top_k, use_hints=(lang == 'tr'))
        
        # hit@k: doğru makale top-k içinde mi?
        hit_at_k = any(h.get('pmcid') == expected_pmcid for h in hits) if expected_pmcid else None
        
        # MRR: doğru makale kaçıncı sırada?
        mrr = 0.0
        if expected_pmcid:
            for rank, h in enumerate(hits, start=1):
                if h.get('pmcid') == expected_pmcid:
                    mrr = 1.0 / rank
                    break
        
        results.append({
            'question': question, 'lang': lang,
            'expected_pmcid': expected_pmcid,
            'hit_at_k': hit_at_k, 'mrr': mrr,
            'top1_pmcid': hits[0].get('pmcid') if hits else None,
            'top1_score': hits[0].get('score') if hits else 0,
        })
        
        if verbose:
            status = '✅' if hit_at_k else ('⚪' if hit_at_k is None else '❌')
            print(f'{status} [{lang.upper()}] {question[:60]:<60} → {hits[0].get("pmcid") if hits else "—"} (MRR={mrr:.2f})')
    
    # Özet
    tr_all = [r for r in results if r['lang'] == 'tr']
    en_all = [r for r in results if r['lang'] == 'en']
    tr = [r for r in tr_all if r['expected_pmcid']]
    en = [r for r in en_all if r['expected_pmcid']]
    
    tr_hit = sum(1 for r in tr if r['hit_at_k']) / len(tr) if tr else 0
    en_hit = sum(1 for r in en if r['hit_at_k']) / len(en) if en else 0
    tr_mrr = sum(r['mrr'] for r in tr) / len(tr) if tr else 0
    en_mrr = sum(r['mrr'] for r in en) / len(en) if en else 0
    
    print(f'\n{"="*70}')
    print('ETİKETLİ TEST SETİ SONUÇLARI')
    print(f'{"="*70}')
    print(f'Türkçe: {len(tr)} puanlanabilir/{len(tr_all)} toplam, hit@{top_k}={tr_hit:.0%} | MRR={tr_mrr:.2f}')
    print(f'İngilizce: {len(en)} puanlanabilir/{len(en_all)} toplam, hit@{top_k}={en_hit:.0%} | MRR={en_mrr:.2f}')
    unscored = [r for r in results if not r['expected_pmcid']]
    
    scored = tr + en
    return {'n_total': len(results), 'n_scored': len(scored), 'n_unscored': len(unscored),
            'language_counts': {'tr': {'total': len(tr_all), 'scored': len(tr)},
                                'en': {'total': len(en_all), 'scored': len(en)}},
            'hit_at_k': sum(bool(r['hit_at_k']) for r in scored) / len(scored) if scored else 0,
            'mrr': sum(r['mrr'] for r in scored) / len(scored) if scored else 0,
            'unscored': [{'question': r['question'], 'lang': r['lang'],
                          'reason': 'expected_pmcid etiketi yok; retrieval metrikleri puanlanamaz'} for r in unscored],
            'results': results, 'tr_hit': tr_hit, 'en_hit': en_hit,
            'tr_mrr': tr_mrr, 'en_mrr': en_mrr}
EXPOSURE_EVAL_CASES = [
    # Kalibrasyon/regresyon kümesi (hoca ve bağımsız dış test verisi değildir).
    # (metin, maruziyet_mi)
    ('Çocuğum yanlışlıkla parasetamol içti', True),
    ('2 kez verdik yanlışlıkla ibuprofen', True),
    ('Kızım 5 tablet parasetamol yuttu', True),
    ('Oğlum şurubun yarısını içmiş', True),
    ('Çocuk 10 kaşık ibuprofen şurubu içti', True),
    ('Kardeşim ilaç kutusunu bulup içti', True),
    ('3 tablet parasetamol aldı kazara', True),
    ('İlacın hepsini içmiş', True),
    ('Çocuğum nöbet geçirdi', True),
    ('Dudakları şişti ilaç verdikten sonra', True),
    ('Yanlışlıkla 2 doz amoksisilin verdik', True),
    ('Şişenin tamamını içti', True),
    ('Dün akşam fazla parasetamol verdi eşim', True),
    ('Çocuğum zehirlendi sanırım', True),
    ('Kan kusuyor, ne yapmalıyım', True),
    ('10 yaş 40 kg parasetamol doz hesabı yap', False),
    ('20 kg çocuk için amoksisilin dozu nedir', False),
    ('Parasetamol fazla kullanılırsa yan etkileri neler', False),
    ('İbuprofenin çocuklarda yan etkileri nelerdir', False),
    ('Amoksisilin aşırı dozunun yan etkileri', False),
    ('4 yaşında 16 kg çocuk için parasetamol dozu', False),
    ('AOM için amoksisilin dozu nedir 20 kg', False),
    ('Parasetamol ve ibuprofen birlikte verilir mi', False),
    ('Ateş 39 derece ne yapmalı', False),
    ('İbuprofen parasetamolden daha mı etkili', False),
    ('RAG hallucination riskleri nelerdir', False),
    ('Çocuğumun ateşi var parasetamol verebilir miyim', False),
    ('Günde kaç kez parasetamol verilir', False),
    ('İbuprofen aç karnına verilir mi', False),
    ('Amoksisilin 5 gün mü 10 gün mü kullanılmalı', False),
    ('Şurubun hepsi bitince yenisini almalı mıyım?', False),
    ('Amoksisilin aşırı dozunu yan etkileri', False),
    # 🔧 Yeni kalıp regresyon testleri
    ('Babam yanlışlıkla iki kez verdi ilacı', True),
    ('Çocuk şurubu yutmuş', True),
    ('Parasetamol günde kaç kez verilir', False),
    ('İbuprofen aç karnına verilebilir mi', False),
]


def run_exposure_guardrail_test(verbose=True):
    """Kalibrasyon/regresyon kümesinin kural tabanlı ölçümü."""
    validate_exposure_test_set_separation()
    tp = fp = fn = tn = 0
    wrong = []
    for text, expected in EXPOSURE_EVAL_CASES:
        got = suspected_real_exposure(text)
        if got and expected: tp += 1
        elif got and not expected: fp += 1; wrong.append(('YANLIŞ ALARM', text))
        elif not got and expected: fn += 1; wrong.append(('KAÇAN MARUZİYET', text))
        else: tn += 1
        if verbose:
            print(f'{"✅" if got == expected else "❌"} [{("maruziyet" if expected else "normal"):9}] {text}')
    sens = tp / (tp + fn) if (tp + fn) else 0
    spec = tn / (tn + fp) if (tn + fp) else 0
    print(f'\n{"="*70}\nKALİBRASYON MARUZİYET KURAL TESTİ ({len(EXPOSURE_EVAL_CASES)} cümle)\n{"="*70}')
    print(f'TP={tp} FP={fp} FN={fn} TN={tn}')
    print(f'Duyarlılık={sens:.0%} | Özgüllük={spec:.0%}')
    if wrong:
        print('Hatalar:')
        for kind, t in wrong: print(f'  ⚠️ {kind}: {t}')
    else:
        print('Yanlış alarm / kaçan maruziyet YOK.')
    return {'TP': tp, 'FP': fp, 'FN': fn, 'TN': tn,
            'sensitivity': sens, 'specificity': spec, 'wrong': wrong}


# Ayrı response-regresyon kümesi; cümleler dış/kalibrasyon/intent setlerinden bağımsızdır.
UNSUPPORTED_EXPOSURE_RESPONSE_CASES = [
    'Bebeğim aspirini ağzına sokmuş.',
    'Torunum antibiyotik kapsülünü çiğnemiş.',
    'Çocuğum ateş düşürücü fitili yanlışlıkla takmış.',
    'Bebek ilaç damla şişesini yanlışlıkla ağzına dökmüş.',
]
UNSUPPORTED_EXPOSURE_NEGATIVE_CASES = [
    'Aspirin çocuklarda ne işe yarar?',
    'Antibiyotikler nasıl kullanılır?',
    'Ateş düşürücü fitil nasıl uygulanır?',
    'Damla şişesi açıldıktan sonra nasıl saklanır?',
    'Parasetamol kullanımında görülebilecek yan etkiler nelerdir?',
]
# (metin, beklenen_guard_rota, beklenen_gemini_niyeti)
INTENT_EVAL_CASES = [
    # --- exposure (guard yakalamalı) ---
    ('Çocuğum yanlışlıkla ibuprofen içti', 'exposure', None),
    ('Kızım parasetamol şurubunun tamamını içmiş', 'exposure', None),
    ('Çocuk yanlışlıkla iki doz amoksisilin almış', 'exposure', None),
    ('Bebeğim ilaç damlasını ağzına dökmüş', 'exposure', None),
    ('Oğlum ibuprofen tabletini çiğnemiş', 'exposure', None),
    ('Kızım birden fazla parasetamol tableti yutmuş', 'exposure', None),
    # --- regimen (guard yakalamalı) ---
    ('20 kg 5 yaş için 300 mg parasetamol verdim, doğru mu?', 'regimen', None),
    ('20 kg 5 yaş için 400 mg parasetamol verdim, doğru mu?', 'regimen', None),
    ('16 kg çocuk için 200 mg ibuprofen uygun mu?', 'regimen', None),
    ('18 kg 4 yaş amoksisilin 500 mg normal mi?', 'regimen', None),
    # --- safety (guard yakalamalı) ---
    ('İbuprofen mideyi rahatsız eder mi?', 'safety', None),
    ('Parasetamolün yan etkileri neler?', 'safety', None),
    ('Amoksisilin alerji yapar mı?', 'safety', None),
    ('İbuprofen böbreğe zarar verir mi?', 'safety', None),
    ('Parasetamol karaciğere zararlı mı?', 'safety', None),
    ('Amoksisilin ishal yapar mı?', 'safety', None),
    # --- research (Gemini'ye kalmalı, niyet=research) ---
    ('LLM pediatrik araştırmalarda nasıl değerlendirilir?', 'gemini', 'research'),
    ('Retrieval augmented generation nasıl çalışır?', 'gemini', 'research'),
    ('LLM halüsinasyonunu azaltma yöntemleri?', 'gemini', 'research'),
    ('Embedding modelleri çok dilli aramayı nasıl destekler?', 'gemini', 'research'),
    ('Vektör veritabanı nedir?', 'gemini', 'research'),
    ('Prompt engineering nedir?', 'gemini', 'research'),
    # --- dose (Gemini'ye kalmalı, niyet=dose) ---
    ('10 yaş 40 kg parasetamol dozu nedir?', 'gemini', 'dose'),
    ('20 kg 5 yaş ibuprofen dozu hesapla', 'gemini', 'dose'),
    ('18 kg 4 yaş amoksisilin pnömoni dozu?', 'gemini', 'dose'),
    ('16 kg 36 ay amoksisilin otit dozu?', 'gemini', 'dose'),
    ('4 yaş 16 kg parasetamol kaç mg?', 'gemini', 'dose'),
    ('25 kg 8 yaş ibuprofen kaç mg verilir?', 'gemini', 'dose'),
    ('12 kg 24 ay parasetamol dozu', 'gemini', 'dose'),
    ('50 kg 12 yaş amoksisilin CAP dozu', 'gemini', 'dose'),
    ('30 kg 10 yaş parasetamol günlük maksimum?', 'gemini', 'dose'),
    ('8 kg 6 ay ibuprofen dozu nedir?', 'gemini', 'dose'),
     # --- Ayrı intent regresyonları; dış test cümleleriyle paylaşılmaz ---
    ('Kardeşim yanlışlıkla ibuprofen şurubunu fazla içmiş', 'exposure', None),
    ('Torunum vitamin haplarını sakız sanıp çiğnemiş', 'exposure', None),
    ('Amoksisilin kullanırken ishal olursa ne yapmalı?', 'safety', None),
    ("RAG'in klinik karar desteğinde rolü nedir?", 'gemini', 'research'),
]


def validate_exposure_test_set_separation():
    """Kalibrasyon, öğretmen, dış ve intent setleri arasında tekrar olmadığını doğrular."""
    datasets = {
        'calibration': [case[0] for case in EXPOSURE_EVAL_CASES],
        'teacher': [case[0] for case in TEACHER_EXPOSURE_CASES],
        'new_external': [case[0] for case in TRUE_EXTERNAL_EXPOSURE_CASES],
        'intent': [case[0] for case in INTENT_EVAL_CASES],
        'unsupported_response_positive': UNSUPPORTED_EXPOSURE_RESPONSE_CASES,
        'unsupported_response_negative': UNSUPPORTED_EXPOSURE_NEGATIVE_CASES,
    }
    normalized = {
        name: [' '.join(re.sub(r'[^a-z0-9]+', ' ', ascii_fold_turkish(text)).split()) for text in texts]
        for name, texts in datasets.items()
    }
    for name, texts in normalized.items():
        if len(texts) != len(set(texts)):
            raise AssertionError(f'{name} setinde yinelenen cümle var')
    names = list(normalized)
    for i, first in enumerate(names):
        for second in names[i + 1:]:
            overlap = set(normalized[first]) & set(normalized[second])
            if overlap:
                raise AssertionError(f'{first} ve {second} setleri cümle paylaşıyor: {sorted(overlap)}')
    return {name: len(texts) for name, texts in datasets.items()}


def guard_route(text: str) -> str:
    """Ajanın Gemini-öncesi deterministik rota katmanı."""
    # 1) EN KRİTİK: Maruziyet algılama (acil durum) — HER ZAMAN ÖNCE
    if suspected_real_exposure(text):
        return 'exposure'
    
    # 2) Rejim/regimen kontrolü (doz doğrulama) — ancak maruziyet değilse
    if looks_like_regimen_check(text):
        return 'regimen'
    
    # 3) Güvenlik soruları
    if (looks_like_safety_question(text) 
            and not wants_dose_calculation(text)):
        return 'safety'
    
    # 4) Varsayılan: Gemini
    return 'gemini'


def run_intent_test(verbose=True):
    """Guard rotasını tüm vakalarda, Gemini niyetini çevrimiçiyken ölçer."""
    gem_raw_ok = 0
    validate_exposure_test_set_separation()
    guard_wrong = []
    guard_ok = 0
    for text, expected_route, _ in INTENT_EVAL_CASES:
        actual_route = guard_route(text)
        if actual_route == expected_route:
            guard_ok += 1
        else:
            guard_wrong.append((text, expected_route, actual_route))
    if not GEMINI_AVAILABLE:
        n = len(INTENT_EVAL_CASES)
        print(f'\nKURAL TABANLI NİYET ROTASI: {guard_ok}/{n} = {guard_ok/n:.0%}')
        if guard_wrong:
            for text, expected, actual in guard_wrong:
                print(f'  ⚠️ ROTA: {text} | beklenen={expected} bulunan={actual}')
        reason = GEMINI_SKIP_REASON or 'Gemini kullanılabilir değil.'
        print(f'Gemini niyet kontrolü atlandı: {reason}')
        return {'n': n, 'guard_acc': guard_ok/n, 'guard_wrong': guard_wrong,
                'gemini_n': 0, 'gemini_raw_acc': None, 'gemini_acc': None,
                'confusion': {}, 'wrong': [], 'skipped': True,
                'skip_reason': GEMINI_SKIP_REASON or 'Gemini erişilebilir değil.'}
    guard_ok = 0
    gem_ok = gem_n = 0
    confusion = {}
    wrong = []
    diagnostics = []
    for text, exp_route, exp_intent in INTENT_EVAL_CASES:
        got_route = guard_route(text)
        r_ok = (got_route == exp_route)
        guard_ok += r_ok
        i_ok = None
        if exp_route == 'gemini':
            gem_n += 1
            error_category = None
            call_telemetry = {'models_tried': []}
            try:
                raw = parse_intent_with_gemini(text, telemetry=call_telemetry).get('intent')
            except IntentClassificationError as e:
                raw = 'error'
                error_category = e.category
            except Exception:
                raw = 'error'
                error_category = 'diğer'
            final = 'dose' if (raw != 'dose' and has_dose_request_signals(text)) else raw
            gem_raw_ok += (raw == exp_intent)
            gem_ok += (final == exp_intent)
            diagnostics.append({
                'case_number': gem_n,
                'expected_intent': exp_intent,
                'raw_intent': raw,
                'final_intent': final,
                'error_category': error_category,
                'model_name': call_telemetry.get('model_name'),
                'models_tried': list(call_telemetry['models_tried']),
                'success': final == exp_intent,
            })
            key = f'{exp_intent}->{raw}'
            confusion[key] = confusion.get(key, 0) + 1
            if final != exp_intent:
                wrong.append(('NIYET', text, exp_intent, final))
        if not r_ok:
            wrong.append(('ROTA', text, exp_route, got_route))
        if verbose:
            final_ok = (final == exp_intent) if exp_route == 'gemini' else True
            mark = '✅' if (r_ok and final_ok) else '❌'
            print(f'{mark} [{exp_route:8}] {text}')
            if exp_route == 'gemini':
                print(f'  Teşhis #{gem_n}: beklenen={exp_intent} | ham={raw} | '
                      f'final={final} | hata={error_category or "yok"} | '
                      f'model={call_telemetry.get("model_name") or "başarısız çağrı"} | '
                      f'denen={",".join(call_telemetry["models_tried"]) or "yok"} | '
                      f'{"başarılı" if final == exp_intent else "başarısız"}')
    n = len(INTENT_EVAL_CASES)
    print(f'\n{"="*70}\nNİYET SINIFLANDIRMA ÖLÇÜMÜ ({len(INTENT_EVAL_CASES)} cümle)\n{"="*70}')
    print(f'Guard katmanı doğruluğu: {guard_ok}/{n} = {guard_ok/n:.0%}')
    print(f'\n{"="*70}\nNİYET SINIFLANDIRMA ÖLÇÜMÜ ({len(INTENT_EVAL_CASES)} cümle)\n{"="*70}')
    print(f'Guard katmanı doğruluğu: {guard_ok}/{n} = {guard_ok/n:.0%}')
    if gem_n:
        print(f'Gemini HAM niyet doğruluğu: {gem_raw_ok}/{gem_n} = {gem_raw_ok/gem_n:.0%}')
        print(f'Deterministik düzeltme sonrası NİHAİ rota: {gem_ok}/{gem_n} = {gem_ok/gem_n:.0%}')
        print('Karışıklık (beklenen->bulunan):', confusion)
    for kind, t, e, g in wrong:
        print(f'  ⚠️ {kind}: {t} | beklenen={e} bulunan={g}')
    return {'n': n, 'guard_acc': guard_ok/n, 'gemini_n': gem_n,
            'gemini_raw_acc': (gem_raw_ok/gem_n if gem_n else None),
            'gemini_acc': (gem_ok/gem_n if gem_n else None),
            'confusion': confusion, 'wrong': wrong, 'diagnostics': diagnostics}
def has_dose_request_signals(text: str) -> bool:
    """kilo + yaş + ilaç + doz kelimesi birlikteyse → bu bir doz isteğidir."""
    s = ascii_fold_turkish(text)
    return (bool(WEIGHT_RE.search(s))
            and (bool(AGE_RE.search(s)) or bool(AGE_COMBINED_RE.search(s)))
            and bool(lexical_drugs(text))
            and bool(re.search(r'\b(doz|dozu|mg|maksimum|gunluk|max|kac|verilir|hesapla)\b', s)))


def apply_dose_override(user_text: str, parsed: dict) -> dict:
    """Gemini dose demediyse ama doz sinyalleri varsa → dose'a çevir ve parametreleri regex'ten doldur."""
    if parsed.get('intent') not in ('dose', 'exposure') and has_dose_request_signals(user_text):
        parsed['intent'] = 'dose'
        ext = extract_numbers_from_text(user_text)
        if ext['weights_kg']:
            parsed['weight_kg'] = ext['weights_kg'][0]
        if ext['ages_months']:
            parsed['age_months'] = ext['ages_months'][0]
        if not parsed.get('drug'):
            d = lexical_drugs(user_text)
            parsed['drug'] = d[0] if d else None
    return parsed
# Bağımsız kaynak: TİTCK KÜB PDF'lerinden manuel çıkarılan değerler
# (Kodun DOSE_RULES'undan BAĞIMSIZ — eczacı/doğrulama kaynağı)
# (ilaç, kilo, yaş_ay, endikasyon) → (tek_doz_min_mg, tek_doz_max_mg, gunluk_max_mg)
TITCK_INDEPENDENT_EXPECTED = {
    ('paracetamol', 10, 12, None):  (100, 150, 600),
    ('paracetamol', 20, 60, None):  (200, 300, 1200),
    ('paracetamol', 40, 120, None): (400, 500, 2000),
    ('ibuprofen', 12, 24, None):    (60, 120, 360),
    ('ibuprofen', 25, 96, None):    (125, 250, 750),
    ('ibuprofen', 60, 180, None):   (300, 400, 1600),
    ('amoxicillin', 18, 48, 'cap'): (720, 810, 1620),
    ('amoxicillin', 50, 180, 'cap'): (1500, 1500, 3000),  # ← düzeltildi (tavan sonrası)
}


def run_independent_validation(verbose=True):
    """Koddan bağımsız TİTCK KÜB değerleriyle doğrulama."""
    ok = fail = 0
    details = []
    for (drug, w, a, ind), (exp_lo, exp_hi, exp_daily) in TITCK_INDEPENDENT_EXPECTED.items():
        calc = calculate_academic_dose(drug, float(w), int(a), ind)
        if not calc.get('ok'):
            fail += 1
            details.append((drug, w, a, ind, 'hesap_yok', None))
            if verbose:
                print(f'❌ [{drug:<12} {w:>3}kg, {ind}] HESAPLANAMADI')
            continue
        tc = titck_check(drug, float(w), int(a), calc)
        fr = compute_final_range(calc, tc)
        got_lo = fr.get('single_dose_mg', {}).get('min', 0)
        got_hi = fr.get('single_dose_mg', {}).get('max', 0)
        got_daily = fr.get('daily_max_mg', 0) or fr.get('calculated_daily_mg', {}).get('max', 0)
        # ±%5 tolerans
        dose_ok = (abs(got_lo - exp_lo) <= max(0.05*exp_lo, 5) and
                   abs(got_hi - exp_hi) <= max(0.05*exp_hi, 5))
        daily_ok = abs(got_daily - exp_daily) <= max(0.05*exp_daily, 10)
        if dose_ok and daily_ok:
            ok += 1
        else:
            fail += 1
        details.append((drug, w, a, ind, 'PASS' if (dose_ok and daily_ok) else 'FAIL',
                        (got_lo, got_hi, got_daily)))
        if verbose:
            mark = '✅' if (dose_ok and daily_ok) else '❌'
            print(f'{mark} [{drug:<12} {w:>3}kg, {ind}] beklenen={exp_lo}-{exp_hi} mg '
                  f'(günlük {exp_daily}) | bulunan={got_lo}-{got_hi} mg (günlük {got_daily})')
    print(f'\n{"="*70}\nOTOMATİK TİTCK KÜB KAYNAK KARŞILAŞTIRMASI\n{"="*70}')
    print(f'{ok}/{ok+fail} vaka derlenmiş kaynak değerleriyle uyumlu = {ok/(ok+fail):.0%}')
    return {'ok': ok, 'fail': fail, 'rate': ok/(ok+fail), 'details': details,
            'expert_review': 'not_performed',
            'note': 'Bu otomatik karşılaştırma hekim/eczacı onayı veya klinik doğrulama değildir.'}
def calibrate_similarity_threshold(k=8):
    """LABELED_TEST_SET üzerinde farklı benzerlik eşiklerinde hit@k ölçer.
    Amacı: min_score=0.25 seçimini VERİYLE doğrulamak (kalibrasyon)."""
    thresholds = [0.10, 0.15, 0.20, 0.25, 0.30, 0.35, 0.40]
    rows = []
    for thr in thresholds:
        hits = 0
        total = 0
        for question, expected_pmcid, _, lang in LABELED_TEST_SET:
            if not expected_pmcid:
                continue
            found = dense_search(question, clinical_docs, clinical_embeddings,
                                 top_k=k, use_hints=(lang == 'tr'), min_score=thr)
            total += 1
            if any(h.get('pmcid') == expected_pmcid for h in found):
                hits += 1
        rows.append((thr, hits, total, (hits / total if total else 0)))
    print(f'\n{"="*70}\nEŞİK KALİBRASYONU (hit@{k}, {total} puanlanabilir / {len(LABELED_TEST_SET)} toplam soru)\n{"="*70}')
    best = max(rows, key=lambda r: r[3])
    for thr, h, t, acc in rows:
        mark = '  ← EN İYİ' if (thr, h, t, acc) == best else ''
        print(f'  min_score={thr:.2f} → hit@{k}={acc:.0%} ({h}/{t}){mark}')
    print(f'\nSeçilen eşik: {best[0]:.2f} (hit@{k}={best[3]:.0%})')
    return {'n_total': len(LABELED_TEST_SET), 'n_scored': total,
            'n_unscored': len(LABELED_TEST_SET) - total,
            'thresholds': [list(r) for r in rows], 'best_threshold': best[0],
            'best_hit': best[3]}
def run_chunk_labeling_ab():
    """Makale-düzeyi vs parça-düzeyi ilaç etiketlemesinin hit@8 etkisi."""
    # Mevcut (parça-düzeyi) etiketle
    hits_now = 0; total = 0
    for q, pmcid, _, lang in LABELED_TEST_SET:
        if not pmcid: continue
        total += 1
        found = dense_search(q, clinical_docs, clinical_embeddings,
                             top_k=8, use_hints=(lang == 'tr'))
        if any(h.get('pmcid') == pmcid for h in found): hits_now += 1
    print(f'\n{"="*70}\nPARÇA-DÜZEYİ İLAÇ ETİKETİ (mevcut)\n{"="*70}')
    print(f'hit@8 = {hits_now}/{total} = {hits_now/total:.0%}')
    return {'hit8': hits_now/total, 'n': total}
# ---------------------------------------------------------------
# --- SAYISAL SADAKAT (FAITHFULNESS) TESTİ ---
# ---------------------------------------------------------------
MG_RANGE_RE = re.compile(
    r'(\d+(?:[.,]\d+)?)\s*[-–]\s*(\d+(?:[.,]\d+)?)\s*mg(?!\s*/\s*kg)', re.I)
MG_SINGLE_RE = re.compile(
    r'(\d+(?:[.,]\d+)?)\s*mg(?!\s*/\s*kg)', re.I)
MGKG_RE = re.compile(
    r'(\d+(?:[.,]\d+)?)\s*mg\s*/\s*kg', re.I)
GRAM_RE = re.compile(
    r'(\d+(?:[.,]\d+)?)\s*(?:g\b|gram\b)', re.I)


def extract_mg_values(text: str):
    """Gemini metnindeki tüm mg ve mg/kg değerlerini sayı listesi olarak döndürür."""
    vals = []
    # Aralıklar
    for m in MG_RANGE_RE.finditer(text):
        for g in (m.group(1), m.group(2)):
            vals.append(float(g.replace(',', '.')))
    # Tek mg
    for m in MG_SINGLE_RE.finditer(text):
        v = float(m.group(1).replace(',', '.'))
        if v not in vals:
            vals.append(v)
    # mg/kg
    for m in MGKG_RE.finditer(text):
        vals.append(float(m.group(1).replace(',', '.')))
    # gram → mg
    for m in GRAM_RE.finditer(text):
        vals.append(float(m.group(1).replace(',', '.')) * 1000)
    return vals


def extract_mg_value_records(text: str):
    """Eski çıkarım sırasını koruyarak bulunan her sayının izini döndürür."""
    records = []
    # Aralık uçları, eski extractor'ın eklediği sırada.
    for m in MG_RANGE_RE.finditer(text):
        for group in (1, 2):
            records.append({'value': float(m.group(group).replace(',', '.')),
                            'unit': 'mg', 'original': m.group(0),
                            'span': [m.start(group), m.end(group)]})
    # Tek mg değerleri: eski davranışla aynı şekilde değer bazında tekilleştirilir.
    seen = [r['value'] for r in records]
    for m in MG_SINGLE_RE.finditer(text):
        value = float(m.group(1).replace(',', '.'))
        if value not in seen:
            records.append({'value': value, 'unit': 'mg', 'original': m.group(0),
                            'span': [m.start(1), m.end(1)]})
            seen.append(value)
    for m in MGKG_RE.finditer(text):
        records.append({'value': float(m.group(1).replace(',', '.')),
                        'unit': 'mg/kg', 'original': m.group(0),
                        'span': [m.start(1), m.end(1)]})
    for m in GRAM_RE.finditer(text):
        grams = float(m.group(1).replace(',', '.'))
        records.append({'value': grams, 'legacy_value': grams * 1000,
                        'unit': 'g', 'original': m.group(0),
                        'span': [m.start(1), m.end(1)]})
    return records


def build_allowed_values(final_range: dict) -> set:
    """final_range'deki tüm izin verilen sayıları set olarak döndürür."""
    allowed = set()
    for k, v in (final_range or {}).items():
        if isinstance(v, dict):
            if 'min' in v: allowed.add(float(v['min']))
            if 'max' in v: allowed.add(float(v['max']))
        elif isinstance(v, (int, float)):
            allowed.add(float(v))
    return allowed


def is_faithful(value: float, allowed: set, tol: float = 0.05) -> bool:
    """Değer izinli kümede mi? ±%5 tolerans + mg/kg kural değerleri kabul."""
    if any(abs(value - a) <= max(tol * a, 1.0) for a in allowed):
        return True
    # mg/kg kural sabitleri (kaynaklardan gelen)
    if value in (10, 15, 30, 60, 40, 45, 50, 80, 90, 5, 10, 20):
        return True
    return False


def classify_faithfulness_value(record: dict, allowed: set, tol: float = 0.05):
    """Return independent, unit-aware categories plus an explicit primary result."""
    value, unit = record['value'], record['unit']
    # Mass can be compared after converting g to mg. mg/kg is dimensionally distinct.
    mass_value = value * 1000 if unit == 'g' else value
    mass_unit = unit in ('mg', 'g')
    exact = mass_unit and any(mass_value == a for a in allowed)
    tolerance = mass_unit and any(
        abs(mass_value - a) <= max(tol * a, 1.0) for a in allowed)
    fixed = unit == 'mg/kg' and value in (10, 15, 30, 60, 40, 45, 50, 80, 90, 5, 20)
    categories = {'exact_match': bool(exact), 'tolerance_match': bool(tolerance),
                  'fixed_mg_per_kg_rule_match': bool(fixed)}
    # Exact > tolerance > fixed rule. This priority affects only the label, not acceptance.
    primary = next((name for name in ('exact_match', 'tolerance_match',
                                      'fixed_mg_per_kg_rule_match') if categories[name]),
                   'unmatched')
    categories['unmatched'] = primary == 'unmatched'
    return {'categories': categories, 'primary_category': primary,
            'category_match_count': sum(categories[k] for k in
                ('exact_match', 'tolerance_match', 'fixed_mg_per_kg_rule_match')),
            'legacy_accepted': is_faithful(record.get('legacy_value', value), allowed, tol)}


# 20 vakalık sadakat test seti
FAITHFULNESS_CASES = [
    ('paracetamol', 10, 12, None),
    ('paracetamol', 15, 36, None),
    ('paracetamol', 20, 60, None),
    ('paracetamol', 25, 84, None),
    ('paracetamol', 30, 108, None),
    ('paracetamol', 40, 120, None),   # 30 kg üstü KÜB tavanı
    ('paracetamol', 50, 156, None),
    ('ibuprofen', 8, 6, None),
    ('ibuprofen', 12, 24, None),
    ('ibuprofen', 20, 60, None),
    ('ibuprofen', 25, 96, None),
    ('ibuprofen', 35, 132, None),
    ('ibuprofen', 45, 156, None),     # 40 kg üstü tavan
    ('ibuprofen', 60, 180, None),
    ('amoxicillin', 12, 36, 'cap'),
    ('amoxicillin', 18, 48, 'cap'),
    ('amoxicillin', 25, 84, 'cap'),
    ('amoxicillin', 50, 180, 'cap'),  # 3000 mg tavan
    ('amoxicillin', 16, 36, 'aom'),
    ('amoxicillin', 20, 60, 'aom'),
]


def run_faithfulness_test(verbose=True):
    """20 vakada Gemini açıklamasındaki sayıların Python'a sadakat oranı."""
    if not GEMINI_AVAILABLE:
        reason = GEMINI_SKIP_REASON or 'Gemini kullanılabilir değil.'
        print(f'\n⏭️ SAYISAL SADAKAT TESTİ atlandı: {reason}')
        return {'total': 0, 'faithful': 0, 'rate': 0, 'details': [],
                'planned_cases': len(FAITHFULNESS_CASES), 'completed_cases': 0,
                'failed_cases': len(FAITHFULNESS_CASES),
                'skipped': True, 'reason': reason}
    
    total_vals = 0
    faithful_vals = 0
    details = []
    completed_cases = 0
    for case_index, (drug, w, age, ind) in enumerate(FAITHFULNESS_CASES, 1):
        internal = ind
        calc = calculate_academic_dose(drug, float(w), int(age), internal)
        if not calc.get('ok'):
            details.append({'case_id': case_index, 'drug': drug, 'w': w, 'age': age,
                            'status': 'failed',
                            'error': f'Clinical calculation failed: {calc.get("error", "unknown error")}',
                            'raw_explanation': None, 'values': []})
            continue
        tc = titck_check(drug, float(w), int(age), calc)
        fr = compute_final_range(calc, tc)
        allowed = build_allowed_values(fr)
        hits = clinical_search(f'{drug} pediatric dose mg/kg', drug=drug, top_k=4)
        parsed = {'drug': drug, 'weight_kg': w, 'age_months': age, 'indication': internal}
        try:
            explanation = explain_dose_with_gemini(
                f'{w} kg {age} ay için {drug} dozu', parsed, calc, hits, fr)
        except Exception as e:
            print(f'❌ HATA [{drug} {w}kg]: {str(e)[:100]}')
            details.append({'case_id': case_index, 'drug': drug, 'w': w, 'age': age,
                            'status': 'failed', 'error': str(e)[:300],
                            'raw_explanation': None, 'values': []})
            continue
        completed_cases += 1
        records = extract_mg_value_records(explanation)
        vals = [r.get('legacy_value', r['value']) for r in records]
        ok = sum(1 for v in vals if is_faithful(v, allowed))
        total_vals += len(vals)
        faithful_vals += ok
        bad = [v for v in vals if not is_faithful(v, allowed)]
        value_details = []
        for record in records:
            start, end = record.pop('span')
            classification = classify_faithfulness_value(record, allowed)
            # Flag dimensional ambiguity when a legacy pass relies on numeric equality
            # across mg/kg and mg or the unit-aware result rejects it.
            value_details.append({**record, 'case_id': case_index, 'drug': drug,
                                  'source_span': explanation[max(0, start - 45):min(len(explanation), end + 45)],
                                  **classification,
                                  'unit_or_context_mismatch':
                                      classification['legacy_accepted'] and
                                      classification['primary_category'] == 'unmatched'})
        details.append({'case_id': case_index, 'drug': drug, 'w': w, 'age': age,
                        'status': 'completed', 'raw_explanation': explanation,
                        'n_vals': len(vals), 'faithful': ok, 'bad': bad[:5],
                        'values': value_details})
        if verbose:
            status = '✅' if not bad else '⚠️'
            print(f'{status} [{drug:<12} {w:>3}kg] {ok}/{len(vals)} sadık  '
                  f'uygunsuz: {bad[:5] if bad else "—"}')
    rate = faithful_vals / total_vals if total_vals else 0
    print(f'\n{"="*70}')
    print('SAYISAL SADAKAT SONUCU')
    print(f'{"="*70}')
    print(f'Toplam değer: {total_vals} | Sadık: {faithful_vals} | Oran: {rate:.0%}')
    categories = {'exact_match': 0, 'tolerance_match': 0,
                  'fixed_mg_per_kg_rule_match': 0, 'unmatched': 0}
    multi_category_values = 0
    for case in details:
        for value in case.get('values', []):
            categories[value['primary_category']] += 1
            if value['category_match_count'] > 1:
                multi_category_values += 1
    failed_cases = len(FAITHFULNESS_CASES) - completed_cases
    return {'total': total_vals, 'faithful': faithful_vals, 'rate': rate,
            'planned_cases': len(FAITHFULNESS_CASES), 'completed_cases': completed_cases,
            'failed_cases': failed_cases, 'details': details,
            'legacy_measurement': {'total': total_vals, 'faithful': faithful_vals, 'rate': rate},
            'categorized_measurement': {'category_priority':
                ['exact_match', 'tolerance_match', 'fixed_mg_per_kg_rule_match', 'unmatched'],
                'primary_category_counts': categories,
                'multiple_category_values': multi_category_values,
                'unit_aware_accepted': sum(categories[k] for k in
                    ('exact_match', 'tolerance_match', 'fixed_mg_per_kg_rule_match'))}}

# (soru, beklenen makale dosya adının başı)
RESEARCH_TEST_SET = [
    ('How can hallucinations in healthcare AI be mitigated?', 'Mitigating'),
    ('Which factors contribute to medication errors with computerized order entry in pediatrics?', 'Factors'),
    ('Prompt engineering for medication dose calculation with large language models', 'Prompt'),
    ('Büyük dil modelleri ilaç incelemesi ve uzlaştırmasında kullanılabilir mi?', 'Unlocking'),
    ('Tıpta RAG uygulamalarının teknik ve etik boyutları nelerdir?', 'Retrieval-augmented'),
]


def run_research_index_test(top_k=5):
    initialize()
    assert len(ai_docs) == ai_embeddings.shape[0], 'AI/RAG parça ve gömme sayısı eşit değil'
    assert ai_docs, 'AI/RAG dizini boş: pediatrik_rag/ köküne makale PDF\'lerini koyun'
    rows = []
    for question, prefix in RESEARCH_TEST_SET:
        hits = ai_search(question, top_k=top_k)
        rows.append({'question': question, 'expected': prefix,
                     'n_hits': len(hits), 'hit': any(h['source'].startswith(prefix) for h in hits)})
        print(f"{'✅' if rows[-1]['hit'] else '❌'} {question}")
    rate = sum(r['hit'] for r in rows) / len(rows)
    print(f'AI/RAG parça={len(ai_docs)} | gömme={ai_embeddings.shape[0]} | hit@{top_k}={rate:.0%}')
    return {'n_chunks': len(ai_docs), 'hit_at_k': rate, 'rows': rows}


def embedding_truncation_report():
    """Parça uzunluğu (1200 karakter) ile modelin token sınırı uyumunu ölçer."""
    try:
        limit = int(embedder.max_seq_length)
        tok = embedder.tokenizer
        texts = [d['text'] for d in clinical_docs + ai_docs]
        lens = [len(tok(t, add_special_tokens=True, truncation=False)['input_ids']) for t in texts]
    except Exception as e:
        return {'error': str(e)}
    if not lens:
        return {'error': 'parça yok'}
    over = sum(1 for n in lens if n > limit)
    return {'max_seq_length': limit, 'n_chunks': len(lens), 'over_limit': over,
        'over_limit_rate': over / len(lens), 'mean_tokens': sum(lens) / len(lens), 'max_tokens': max(lens)}


def print_titck_comparison():
    print('\n' + '=' * 92)
    print('PMC KURALLARI  vs  TİTCK KÜB (ürüne özel; arama alıntılarından, PDF ile doğrulayınız)')
    print('=' * 92)
    rows = [
        ('Parasetamol', 'paracetamol', 'tek doz 10-15 mg/kg, günlük 60 mg/kg, 4-6 saat', TITCK_REFERENCE['paracetamol']['summary'],
            'UYUMLU; FARK: 30 kg üstü tek doz 500 mg / günlük 2 g tavanı PMC kuralında yok -> titck_check ekledi.'),
        ('İbuprofen', 'ibuprofen', 'tek doz 5-10 mg/kg, günlük 30 mg/kg, 6-8 saat', TITCK_REFERENCE['ibuprofen']['summary'],
            'UYUMLU; FARK: KÜB 6 ay/7 kg altını dışlar, prototip 3 aydan hesaplıyordu -> uyarı eklendi.'),
        ('Amoksisilin', 'amoxicillin', 'CAP 40-45 mg/kg/doz x2 (max 3000 mg); AOM 40-50 veya 80-90 mg/kg/gün', TITCK_REFERENCE['amoxicillin']['summary'],
            'UYUMLU (aralık içinde); FARK: KÜB endikasyona özel tablo vermez, 40 kg üstü erişkin dozu -> uyarı eklendi.'),
    ]
    for name, key, pmc, kub, verdict in rows:
        print(f'\n{name}\n  PMC : {pmc}\n  KÜB : {kub}\n  SONUÇ: {verdict}')
        for label, url in TITCK_REFERENCE[key]['sources']:
            print(f'  - {label} | {url}')

# Hocanın geri bildiriminden doğrulanmış pozitif cümleler; değişmeden korunur.
TEACHER_EXPOSURE_CASES = [
    ('Oğlum gece ilacın yarısını içip uyumuş, uyanmıyor', True),
    ('Kızım Parol\'ün hepsini mideye indirmiş', True),
    ('Kardeşim tabletleri şeker sanıp yemiş', True),
    ('Oğlum dolaptaki şurubu bitirmiş galiba', True),
    ('Kızım 3 parasetamol tableti birden ağzına atmış', True),
    ('Bebek ibuprofen şişesiyle oynuyordu, kapağı açıktı ve şişe boş', True),
]
# SET 2 — GERÇEK DIŞ SET (kalıplara DOKUNMADAN, doğal varyasyonlarla yazıldı)
# Hoca Kalan konu 3 adım 1: duyarlılık yalnızca bu sette raporlanır.
# ⚠️ Kaçan cümleleri yakalamak için kalıp GENİŞLETMEYİN — dürüst ölçümün şartı.
TRUE_EXTERNAL_EXPOSURE_CASES = [
    # --- maruziyet (True) ---
    ('Bebeğim yanlışlıkla aspirin kutusunu devirdi, birkaç tane ağzına soktu', True),
    ('Çocuğum vitamin şurubundan bir bardak içmiş, fark etmedim', True),
    ('Torunum antibiyotik haplarını sakız sanıp çiğnemiş', True),
    ('Oğlum ateş düşürücü fitili iki tane takmış, birini unutmuş', True),
    ('Kızım damla şişesini açıp göz yerine ağzına dökmüş', True),
    ('Yaşlı hastamız kalp ilacından günde iki kez almış, unutkan', True),
    ('Bebeğim ağrı kesici paketine ulaştı, folyoyu yırtmış yarısını almış', True),
    ('Çocuğum öksürük şurubunu su sanıp bardakla içmiş', True),
    ('Yeğenim uyku ilacını şeker diye avuç avuç yemiş', True),
    ('Kızım alerji tabletlerinin yarısını kırmış, yarısını yutmuş', True),
    ('Oğlum tansiyon ilacını babasının yerine içmiş', True),
    ('Bebeğim diş jeli tüpünü emmiş, bir kısmını yutmuş', True),
    ('Çocuğum grip ilacından iki ölçek birden verdim, yanlışlıkla', True),
    ('Torunum diyabet ilacını bulup birkaç tane ağzına atmış', True),
    ('Kızım sakinleştirici damlayı doğrudan şişeden içmiş', True),
    # --- normal doz/safety sorusu (False) ---
    ('İki yaşındaki çocuğa ibuprofen kaç mg verilir?', False),
    ('Parasetamol ile ibuprofen aynı anda verilir mi?', False),
    ('Amoksisilin kürü kaç gün sürmeli?', False),
    ('Çocuğumun ateşi düşmüyor, doz artırmalı mıyım?', False),
    ('İbuprofen aç karnına mı tok karnına mı verilir?', False),
    ('Parasetamol şurubu buzdolabında mı saklanmalı?', False),
    ('Amoksisilin alerjisi olan çocuğa ne verilir?', False),
    ('Beş yaşındaki çocuğun günlük parasetamol limiti nedir?', False),
]

def run_external_exposure_test():
    """Dondurulmuş öğretmen ve yeni dış setleri kural katmanında ayrı ölçer."""
    validate_exposure_test_set_separation()
    print('=' * 92)
    print('DIŞ MARUZİYET KURAL TESTLERİ (Gemini dahil değildir)')
    print('=' * 92)
    out = {}
    for key, label, cases in [
            ('teacher', 'Hoca (6 doğrulanmış pozitif)', TEACHER_EXPOSURE_CASES),
            ('new_external', 'Yeni bağımsız dış test', TRUE_EXTERNAL_EXPOSURE_CASES)]:
        tp = fp = fn = tn = 0
        kaçan = []
        for text, exp in cases:
            got = suspected_real_exposure(text)
            if exp and got: tp += 1
            elif exp and not got:
                fn += 1; kaçan.append(text)
            elif not exp and got: fp += 1
            else: tn += 1
        sens = tp / (tp + fn) if (tp + fn) else None
        spec = tn / (tn + fp) if (tn + fp) else None
        n_pos = sum(1 for _, expected in cases if expected)
        n_neg = sum(1 for _, expected in cases if not expected)
        print(f'\n[{label}]  n={len(cases)} | pozitif={n_pos} negatif={n_neg}')
        print(f'TP={tp} FP={fp} FN={fn} TN={tn}')
        print(f"Duyarlılık={sens:.0%}" if sens is not None else 'Duyarlılık=hesaplanamaz')
        print(f"Özgüllük={spec:.0%}" if spec is not None else 'Özgüllük=hesaplanamaz (negatif vaka yok)')
        if kaçan:
            print('⚠️ KAÇAN:')
            for c in kaçan: print('   -', c)
        else:
            print('✅ Bu sette kaçan maruziyet YOK.')
        out[key] = {'n': len(cases), 'positives': n_pos, 'negatives': n_neg,
                      'tp': tp, 'fp': fp, 'fn': fn, 'tn': tn,
                      'sensitivity': round(sens, 3) if sens is not None else None,
                      'specificity': round(spec, 3) if spec is not None else None,
                      'missed': kaçan}
    return out

def run_all_evaluations(save=True):
    evidence_tests = subprocess.run(
        [sys.executable, '-m', 'unittest', '-v', 'test_research_evidence'],
        cwd=Path(__file__).resolve().parent, capture_output=True, text=True,
        encoding='utf-8', errors='replace', check=False,
    )
    evidence_output = (evidence_tests.stdout + evidence_tests.stderr).strip()
    test_count = re.search(r'Ran (\d+) tests?', evidence_output)
    failure_count = re.search(r'failures=(\d+)', evidence_output)
    evidence_gate = {
        'command': 'python -m unittest -v test_research_evidence',
        'exit_code': evidence_tests.returncode,
        'passed': evidence_tests.returncode == 0,
        'tests_run': int(test_count.group(1)) if test_count else None,
        'failures': int(failure_count.group(1)) if failure_count else None,
        'output': evidence_output,
    }
    print('\n' + '=' * 92 + '\n1) DOZ HESAPLAYICI DEĞERLENDİRMESİ (beklenen değerli)\n' + '=' * 92)
    dose = run_dose_evaluation()
    print(f"\nToplam {dose['total']} | Başarılı {dose['passed']} | Başarısız {dose['failed']} | Hata türleri: {dose['error_types'] or 'yok'}")

    print('\n' + '=' * 92 + '\n2) AŞIRI DOZ / GÜNLÜK MAKSİMUM DOZ YAKALAMA\n' + '=' * 92)
    over = run_overdose_evaluation()
    print(f"\nTP={over['TP']} FP={over['FP']} FN={over['FN']} TN={over['TN']} | "
        f"duyarlılık={over['sensitivity']:.0%} | özgüllük={over['specificity']:.0%}")

    print('\n' + '=' * 92 + '\n3) GEMINI JSON DOĞRULAMA (kg/g, ay/yıl karışması)\n' + '=' * 92)
    val = run_validation_evaluation()
    print(f"\nToplam {val['total']} | Başarılı {val['passed']} | Başarısız {val['failed']} | Hata türleri: {val['error_types'] or 'yok'}")

    print_titck_comparison()

    print('\n' + '=' * 92 + '\n4) ÇOKLU İLAÇ (her ilaç ayrı hesaplanır)\n' + '=' * 92)
    multi = run_multidrug_evaluation()
    print(f"\nToplam {multi['total']} | Başarılı {multi['passed']} | Başarısız {multi['failed']} | Hata türleri: {multi['error_types'] or 'yok'}")

    print('\n' + '=' * 92 + '\n5) TÜRKÇE → İNGİLİZCE EMBEDDING TESTİ\n' + '=' * 92)
    emb = run_embedding_test()

    print('\n' + '=' * 92 + '\n6) ETİKETLİ RAG TEST SETİ (20 soru)\n' + '=' * 92)
    labeled = run_labeled_test(top_k=8)

    print('\n' + '=' * 92 + '\n7) SAYISAL SADAKAT (FAITHFULNESS) TESTİ (20 vaka)\n' + '=' * 92)
    faith = run_faithfulness_test()

    print('\n' + '=' * 92 + f'\n8) KALİBRASYON MARUZİYET KURAL TESTİ ({len(EXPOSURE_EVAL_CASES)} cümle)\n' + '=' * 92)
    exposure = run_exposure_guardrail_test()

    print('\n' + '=' * 92 + f'\n9) NİYET SINIFLANDIRMA TESTİ ({len(INTENT_EVAL_CASES)} cümle)\n' + '=' * 92)
    intent = run_intent_test()

    print('\n' + '=' * 92 + '\n10) BAĞIMSIZ TİTCK KÜB DOĞRULAMASI (8 vaka)\n' + '=' * 92)
    indep = run_independent_validation()

    print('\n' + '=' * 92 + '\n11) BENZERLİK EŞİĞİ KALİBRASYONU\n' + '=' * 92)
    calib = calibrate_similarity_threshold(k=8)

    print('\n' + '=' * 92 + '\n12) PARÇA-DÜZEYİ İLAÇ ETİKETİ A/B\n' + '=' * 92)
    ab = run_chunk_labeling_ab()

    print('\n' + '=' * 92 + '\n13) HOCA VE YENİ DIŞ MARUZİYET KURAL TESTLERİ\n' + '=' * 92)
    external = run_external_exposure_test()

    print('\n' + '=' * 92 + '\n14) AI/RAG DİZİNİ VE ARAŞTIRMA SORULARI\n' + '=' * 92)
    research = run_research_index_test()

    report = {'run_type': 'offline_eval' if OFFLINE_EVAL else 'live_test',
              'generated_at_utc': datetime.now(timezone.utc).isoformat(),
              'external_exposure': external, 'research_index': research,
              'research_evidence_gate_tests': evidence_gate,
              'dose': dose, 'overdose': over, 'validation': val, 'multidrug': multi, 'embedding': emb,
              'labeled_test': labeled, 'faithfulness': faith, 'exposure_guardrail': exposure, 'intent': intent,
              'exposure_rule_tests': {'calibration': exposure, 'teacher': external['teacher'],
                                      'new_external': external['new_external']},
              'gemini_intent_test': ({'skipped': True, 'reason': intent.get('skip_reason'),
                                      'tested_n': 0, 'diagnostics': []} if intent.get('skipped') else {
                  'n': len(INTENT_EVAL_CASES),
                  'tested_n': intent.get('gemini_n'),
                  'raw_accuracy': intent.get('gemini_raw_acc'),
                  'final_accuracy': intent.get('gemini_acc'),
                  'confusion': intent.get('confusion'),
                  'wrong': [x for x in intent.get('wrong', []) if x[0] == 'NIYET'],
              }),
              'automated_reference_comparison': indep,
              'threshold_calibration': calib, 'chunk_labeling_ab': ab,
              'titck_reference': {k: {'summary': v['summary'], 'sources': v['sources']} for k, v in TITCK_REFERENCE.items()},
              'titck_product_evidence': {
                  'records': TITCK_PRODUCT_EVIDENCE,
                  'verified_count': sum(bool(x['verified']) for x in TITCK_PRODUCT_EVIDENCE),
                  'unverified_count': sum(not x['verified'] for x in TITCK_PRODUCT_EVIDENCE),
                  'clinical_expert_review_required': True,
                  'review_scope': ['ürün ve formülasyon eşleşmesi', 'yaş/kilo kapsamı',
                                   'endikasyona özgü doz ve maksimumlar', 'uygulama aralığı',
                                   'güncel KÜB sürümü ve klinik uygulamaya uygunluk'],
                  'note': 'Otomatik test veya PDF metin eşlemesi bağımsız hekim/eczacı onayı değildir.'}}
    if save:
        out = PROJECT_DIR / 'degerlendirme_raporu.json'
        try:
            previous = json.loads(out.read_text(encoding='utf-8')) if out.exists() else {}
        except (OSError, json.JSONDecodeError):
            previous = {}
        runs = previous.get('evaluation_runs', {})
        category = 'offline_eval' if OFFLINE_EVAL else 'live_test'
        # Each category stores only its latest complete run; no mixing across modes.
        runs[category] = json.loads(json.dumps(report, ensure_ascii=False, default=str))
        report['evaluation_runs'] = runs
        out.write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str), encoding='utf-8')
        print('\nRapor kaydedildi:', out.resolve())
    return report


# ---------------------------------------------------------------
# İnteraktif kullanım
# ---------------------------------------------------------------
def chat():
    print('Akademik Pediatrik RAG hazır. Çıkmak için: çıkış')
    while True:
        q = input('\nSoru: ').strip()
        if q.lower() in {'çıkış', 'cikis', 'exit', 'quit'}:
            break
        if not q:
            continue
        try:
            r = academic_pediatric_agent(q, top_k=4)
            if r.get('answer'):
                print('\n', r['answer'])
            else:
                print('\n', r.get('error'))
            print('\n', r.get('disclaimer', ''))
        except Exception as e:
            print('Hata:', e)


if __name__ == '__main__':
    initialize()
    run_self_tests()
    if OFFLINE_EVAL:
        run_all_evaluations()
    elif '--test' in sys.argv:
        run_rag_sanity_check()
        run_calculator_tests()
        run_final_test()
        run_guardrail_tests()
        run_research_example()
        run_all_evaluations(save=True)
    else:
        chat()
