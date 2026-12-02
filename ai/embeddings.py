import json
import os
import numpy as np
import hashlib
import re

_embedding_model = None
_vectorizer = None

def get_embedding_model():
    global _embedding_model
    if os.environ.get('USE_LIGHTWEIGHT_EMBEDDINGS', '').lower() in ('1', 'true', 'yes'):
        return None
    if _embedding_model is None:
        try:
            from sentence_transformers import SentenceTransformer
            for model_name, local_only in (
                ('all-MiniLM-L6-v2', True),
                ('paraphrase-multilingual-MiniLM-L12-v2', True),
                ('all-MiniLM-L6-v2', False),
            ):
                try:
                    _embedding_model = SentenceTransformer(model_name, local_files_only=local_only)
                    break
                except Exception:
                    continue
            if _embedding_model is None:
                _embedding_model = False
        except Exception:
            # sentence_transformers not installed or failed to load
            _embedding_model = False
    return _embedding_model if _embedding_model is not False else None

def get_fallback_vectorizer():
    """
    High-speed, memory-efficient feature vectorizer using HashingVectorizer from scikit-learn.
    Produces fixed 128-dimensional L2-normalized dense embeddings for any text.
    Ensures vector similarity search works 100% reliably out of the box.
    """
    global _vectorizer
    if _vectorizer is None:
        try:
            from sklearn.feature_extraction.text import HashingVectorizer
            _vectorizer = HashingVectorizer(n_features=128, alternate_sign=False, norm='l2')
        except Exception:
            _vectorizer = False
    return _vectorizer if _vectorizer is not False else None

def _hash_embed(text):
    """Deterministic token frequency embedding fallback if scikit-learn is unavailable."""
    words = re.findall(r'\b[a-zA-Z0-9_]{2,}\b', text.lower())
    vec = np.zeros(128, dtype=np.float32)
    if not words:
        return vec.tolist()
    for w in words:
        h = int(hashlib.md5(w.encode('utf-8')).hexdigest(), 16) % 128
        vec[h] += 1.0
    norm = np.linalg.norm(vec)
    if norm > 0:
        vec = vec / norm
    return vec.tolist()

def embed_text(text):
    if not text or not text.strip():
        return np.zeros(128, dtype=np.float32).tolist()
    
    # 1. Try SentenceTransformer
    model = get_embedding_model()
    if model is not None:
        try:
            embedding = model.encode([text])[0]
            return embedding.tolist()
        except Exception:
            pass
    
    # 2. Try scikit-learn HashingVectorizer
    vec = get_fallback_vectorizer()
    if vec is not None:
        try:
            sparse = vec.transform([text])
            dense = sparse.toarray()[0]
            return dense.tolist()
        except Exception:
            pass
    
    # 3. Deterministic hash embed
    return _hash_embed(text)

def embed_texts(texts):
    if not texts:
        return []
    
    model = get_embedding_model()
    if model is not None:
        try:
            embeddings = model.encode(texts)
            return [e.tolist() for e in embeddings]
        except Exception:
            pass
    
    vec = get_fallback_vectorizer()
    if vec is not None:
        try:
            sparse = vec.transform(texts)
            dense = sparse.toarray()
            return [row.tolist() for row in dense]
        except Exception:
            pass
    
    return [_hash_embed(t) for t in texts]

def cosine_similarity(vec1, vec2):
    if not vec1 or not vec2:
        return 0.0
    v1 = np.array(vec1, dtype=np.float32)
    v2 = np.array(vec2, dtype=np.float32)
    if v1.shape != v2.shape:
        return 0.0
    dot = np.dot(v1, v2)
    norm = np.linalg.norm(v1) * np.linalg.norm(v2)
    if norm == 0:
        return 0.0
    return float(dot / norm)
