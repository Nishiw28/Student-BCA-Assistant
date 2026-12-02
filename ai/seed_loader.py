"""
Automatic Lightweight Knowledge-Base Seeder for Ephemeral Cloud Deployments (Render).

Exports all processed college documents, chunks, and syllabus topics into a compact
gzipped JSON bundle (`ai/seed_kb.json.gz` without heavy embeddings) and automatically
re-hydrates an empty SQLite/PostgreSQL database on startup using the configured
embedder (`HashingVectorizer` 128-dim on Render Free Tier).
"""

import gzip
import json
import os
from datetime import datetime

from extensions import db
from models import Document, DocumentChunk, SyllabusTopic
from ai.embeddings import embed_texts

SEED_FILE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "seed_kb.json.gz")


def export_seed_bundle(output_path=SEED_FILE_PATH):
    """Exports processed college docs, chunk texts, and syllabus topics to gzip JSON."""
    docs = (
        Document.query.filter(
            Document.student_id.is_(None),
            Document.status == "processed",
        )
        .order_by(Document.id.asc())
        .all()
    )
    doc_payload = []
    doc_id_to_idx = {}
    for idx, d in enumerate(docs):
        doc_id_to_idx[d.id] = idx
        chunks = (
            DocumentChunk.query.filter_by(document_id=d.id)
            .order_by(DocumentChunk.chunk_index.asc())
            .all()
        )
        doc_payload.append({
            "filename": d.filename,
            "original_name": d.original_name,
            "file_type": d.file_type,
            "semester": d.semester,
            "subject": d.subject,
            "unit": d.unit,
            "doc_type": d.doc_type,
            "chunks": [c.content for c in chunks],
        })

    syl_rows = SyllabusTopic.query.order_by(SyllabusTopic.id.asc()).all()
    syl_payload = []
    for s in syl_rows:
        if s.document_id not in doc_id_to_idx:
            continue
        syl_payload.append({
            "doc_idx": doc_id_to_idx[s.document_id],
            "semester": s.semester,
            "course_code": s.course_code,
            "subject": s.subject,
            "subject_key": s.subject_key,
            "unit_number": s.unit_number,
            "unit_title": s.unit_title,
            "topics_text": s.topics_text,
        })

    data = {"documents": doc_payload, "syllabus_topics": syl_payload}
    with gzip.open(output_path, "wt", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    return len(doc_payload), sum(len(d["chunks"]) for d in doc_payload), len(syl_payload)


def ensure_seed_knowledge_base(seed_path=SEED_FILE_PATH):
    """
    If the database has 0 college documents (fresh cloud container / ephemeral reset),
    populates all documents, chunks, and syllabus topics from seed_kb.json.gz cleanly.
    """
    if Document.query.filter(Document.student_id.is_(None)).count() > 0:
        return False
    if not os.path.exists(seed_path):
        return False

    try:
        with gzip.open(seed_path, "rt", encoding="utf-8") as f:
            data = json.load(f)

        docs_data = data.get("documents", [])
        syl_data = data.get("syllabus_topics", [])
        if not docs_data:
            return False

        all_chunk_texts = []
        chunk_slices = []
        now = datetime.utcnow()
        created_docs = []

        for d_item in docs_data:
            chunks = d_item.get("chunks", [])
            doc = Document(
                filename=d_item["filename"],
                original_name=d_item["original_name"],
                file_type=d_item["file_type"],
                status="processed",
                uploaded_at=now,
                chunk_count=len(chunks),
                semester=d_item.get("semester"),
                subject=d_item.get("subject"),
                unit=d_item.get("unit"),
                doc_type=d_item.get("doc_type"),
            )
            db.session.add(doc)
            created_docs.append((doc, chunks))
            start = len(all_chunk_texts)
            all_chunk_texts.extend(chunks)
            chunk_slices.append((start, len(all_chunk_texts)))

        db.session.flush()  # Assigns doc.id values cleanly

        chunk_embeddings = embed_texts(all_chunk_texts) if all_chunk_texts else []
        for (doc, chunks), (start, end) in zip(created_docs, chunk_slices):
            embs = chunk_embeddings[start:end]
            for c_idx, (c_text, c_emb) in enumerate(zip(chunks, embs)):
                db.session.add(DocumentChunk(
                    document_id=doc.id,
                    chunk_index=c_idx,
                    content=c_text,
                    embedding_json=json.dumps(c_emb) if c_emb else None,
                    created_at=now,
                ))

        if syl_data:
            syl_texts = [
                f"Semester {s['semester']} {s['subject']} Unit {s.get('unit_number', '')} {s['unit_title']} {s['topics_text'][:500]}"
                for s in syl_data
            ]
            syl_embs = embed_texts(syl_texts)
            for s, s_emb in zip(syl_data, syl_embs):
                doc_idx = s.get("doc_idx", 0)
                if 0 <= doc_idx < len(created_docs):
                    db.session.add(SyllabusTopic(
                        document_id=created_docs[doc_idx][0].id,
                        semester=s["semester"],
                        course_code=s.get("course_code"),
                        subject=s["subject"],
                        subject_key=s["subject_key"],
                        unit_number=s.get("unit_number"),
                        unit_title=s["unit_title"],
                        topics_text=s["topics_text"],
                        embedding_json=json.dumps(s_emb) if s_emb else None,
                        created_at=now,
                    ))

        db.session.commit()
        print(f"Seeded {len(created_docs)} documents, {len(all_chunk_texts)} chunks, {len(syl_data)} syllabus topics.")
        return True
    except Exception as e:
        db.session.rollback()
        print("Knowledge base seed warning:", e)
        return False
