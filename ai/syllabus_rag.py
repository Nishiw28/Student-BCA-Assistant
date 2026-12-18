"""
Syllabus-First Intelligent RAG & Metadata Organization for NCSC BCA AI Assistant.

Workflow:
  1. Classifies existing college documents with (semester, subject, unit, doc_type)
     using document content + reliable prefixes (leaving uncertain docs unclassified).
  2. Parses actual indexed Syllabus PDFs into clean SyllabusTopic rows
     (semester, course_code, subject, subject_key, unit_number, unit_title, topics_text, embedding).
  3. Matches incoming student questions against SyllabusTopic entries using dense
     semantic similarity + keyword/synonym matching with a strict confidence gate.
  4. When a syllabus match is found, retrieves notes strictly filtered to that
     semester + subject (no cross-semester or cross-subject pollution).
"""

import json
import re
from datetime import datetime

from extensions import db
from models import Document, DocumentChunk, SyllabusTopic
from ai.embeddings import embed_text, cosine_similarity, get_embedding_model
from ai.rag import clean_extracted_text, RAG_STOPWORDS


# Canonical subject keys aligning Document.subject and SyllabusTopic.subject_key
# Checked against filename first (word-boundary safe), then chunk text fallback.
SUBJECT_NAME_REGEX_RULES = [
    ("ANN&DL", [r"ann\s*&\s*dl", r"\banndl\b", r"artificial\s+neural\s+network"]),
    ("AIMDD", [r"\baimdd\b", r"fp\s*growth", r"\bapriori\b", r"\bstremlit\b", r"\bstreamlit\b", r"steps\s+in\s+preprocessing"]),
    ("FLOS", [r"\bflos\b", r"\blinux\b", r"\bunix\b", r"\bchown\b", r"\bumask\b", r"less\s+tr\s+cmd"]),
    ("BNTA", [r"\bbnta\b", r"network\s+technolog", r"\bosi\b", r"network\s+topology", r"classful\s+ip", r"working\s+of\s+email"]),
    ("E-Commerce & Cyber Security", [r"e[\s_-]*commerce", r"cyber\s+security", r"cyber\s+crime"]),
    ("Computer Graphics", [r"computer\s+graphics", r"\bbresenham\b"]),
    ("Agentic AI", [r"agentic\s+ai"]),
    ("AGI", [r"artificial\s+general\s+intelligence"]),
    ("IOT", [r"\baiot\b", r"\biot\b", r"internet\s+of\s+things"]),
    ("JAVA", [r"\bjava\b"]),
    ("AIOPD", [r"\baiopd\b", r"a\s*i\s*oops", r"a\s*i\s*o\s*p\s*d"]),
    ("R Programming", [r"r\s+program+ing", r"r\s+progarm+ing", r"\br\s+imp\b", r"\br\s+unit\b"]),
    ("WD", [r"\bwd1?\b", r"\bweb\b", r"web\s+design"]),
    ("ML", [r"\bmachine\s+lear+ing\b", r"\bfml\b", r"\bml\b", r"random\s+forest"]),
    ("DRA", [r"\bdra\b", r"row\s+id\s+and\s+row\s+num", r"sql\s+index", r"data\s+retrieval"]),
    ("OS", [r"operating\s+system", r"\bos\b"]),
    ("OSB", [r"organizational\s+structure", r"\bmanagement\b", r"\bmotivation\b", r"\bleadership\b", r"\bbpo\b"]),
    ("Python", [r"ps\s+using\s+python", r"programming\s+skills\s+using\s+python"]),
    ("CPPM", [r"\bcppm\b", r"c\s+practical"]),
    ("DPA", [r"\bdpa\b", r"data\s+processing\s+and\s+analysis"]),
    ("BKS", [r"\bbks\b", r"bharatiya\s+knowledge", r"subhashitani", r"satyakama", r"blue\s+jackal", r"little\s+prince", r"sem\s+1\s+5\s+marks"]),
    ("Mathematics", [r"\bmath(?:ematics)?\b"]),
    ("AI", [r"introduction\s+to\s+artificial\s+intelligence", r"\bai\b", r"nltk", r"openai"]),
]

SUBJECT_CONTENT_RULES = [
    ("ANN&DL", ["artificial neural network", "convolutional neural network", "backpropagation", "activation function"]),
    ("AIMDD", ["apriori", "fp-growth", "fp growth", "association rule", "streamlit"]),
    ("FLOS", ["linux operating system", "shell script", "umask", "chown", "grep", "awk"]),
    ("BNTA", ["osi model", "classful ip", "network topology", "manet", "tcp/ip"]),
    ("E-Commerce & Cyber Security", ["e-commerce", "electronic commerce", "cyber security", "cyber crime"]),
    ("IOT", ["internet of things", "arduino", "raspberry pi", "mqtt", "iot sensors"]),
    ("JAVA", ["public static void main", "java programming", "javafx", "multithreading in java", "jdbc"]),
    ("AIOPD", ["object oriented programming", "stack", "queue", "binary tree", "state space"]),
    ("R Programming", ["data frame", "ggplot", "r programming", "statistical analysis using r"]),
    ("WD", ["html5", "css", "bootstrap", "javascript", "dom manipulation"]),
    ("ML", ["supervised learning", "unsupervised learning", "linear regression", "logistic regression", "random forest", "decision tree"]),
    ("DRA", ["sql index", "row_id", "rownum", "stored procedure", "normalization"]),
    ("OS", ["operating system", "process scheduling", "deadlock", "paging", "semaphore"]),
    ("OSB", ["organizational structure", "maslow", "leadership style", "business process outsourcing"]),
    ("Python", ["python interpreter", "python list", "tuple", "dictionary"]),
    ("CPPM", ["c language", "printf", "scanf", "pointer", "while loop"]),
    ("DPA", ["worksheet", "pivot table", "excel formula"]),
    ("BKS", ["bharatiya knowledge", "indian knowledge system"]),
    ("AI", ["artificial intelligence", "turing test", "intelligent agent", "natural language toolkit"]),
]

# Known VNSGU syllabus courses as fallback markers when OCR distorts table headings
SYLLABUS_COURSE_ANCHORS = [
    ("1", "101", "Communication Skills", "Communication Skills", [r"Course\s+Code\s*:?\s*101\b.*?(?:Course\s+Title|COMMUNICATION)"]),
    ("1", "102", "Mathematics", "Mathematics", [r"Course\s+Code\s*:?\s*102\b.*?MATHEMATICS"]),
    ("1", "103-02", "Introduction to Artificial Intelligence", "AI", [r"Course\s+Code\s*:?\s*103(?:-02)?\b.*?Introduction\s+to\s+Artificial"]),
    ("1", "104", "Computer Programming & Programming Methodology (CPPM)", "CPPM", [r"Course\s+Code\s*:?\s*104\b.*?Computer\s+Programming"]),
    ("1", "105-02", "Data Processing and Analysis (DPA)", "DPA", [r"Course\s+Code\s*:?\s*105(?:-02)?\b.*?Data\s+Processing"]),
    ("2", "202-02", "Organizational Structure and Behaviour", "OSB", [r"Course\s+Code\s*:?\s*202-02\b.*?Organizational\s+Structure"]),
    ("2", "203", "Operating System", "OS", [r"Course\s+Code\s*:?\s*203\b.*?Operating\s+System"]),
    ("2", "204-02", "Programming Skills using Python", "Python", [r"Course\s+Code\s*:?\s*204(?:-02)?\b.*?Programming\s+Skills"]),
    ("2", "205-02", "Data Retrieval and Analysis (DRA)", "DRA", [r"Course\s+Code\s*:?\s*205(?:-02|-01)?\b.*?Data\s+Retrieval"]),
    ("3", "302-02", "Statistical Analysis using R", "R Programming", [r"Course\s+Code\s*:?\s*302-02\b.*?Statistical\s+Analysis"]),
    ("3", "303", "Foundations of Machine Learning", "ML", [r"Unit\s*-?\s*1\s*:\s*Fundamentals\s+of\s+AI\s+and\s+Machine\s+Learning"]),
    ("3", "304-05", "AI-Oriented Programming and Data Structures in Python (AIOPD)", "AIOPD", [r"Course\s+Code\s*:?\s*304-05\b.*?AI-Oriented"]),
    ("3", "305-05", "Web Designing - I", "WD", [r"Course\s+Code\s*:?\s*305-05\b.*?Web\s+Designing"]),
    ("4", "402-01", "Internet of Things (IoT)", "IOT", [r"Course\s+Code\s*:?\s*402\s*-?\s*01\b.*?IoT"]),
    ("4", "403", "Java Programming Language", "JAVA", [r"Course\s+Code\s*:?\s*403\b.*?Java\s+Programming"]),
    ("4", "404", "Machine Learning and Data Visualization", "ML", [r"Course\s+Code\s*:?\s*404\b.*?Machine\s+Learning"]),
    ("5", "AI-501", "Fundamentals of Linux Operating System (FLOS)", "FLOS", [r"AI-?501\s*:\s*Fundamentals\s+of\s+Linux"]),
    ("5", "AI-502", "Basics of Network Technology Applications (BNTA)", "BNTA", [r"AI-?502\s*:\s*Basics\s+of\s+Network"]),
    ("5", "AI-503", "Applied AI: Model Development and Deployment (AIMDD)", "AIMDD", [r"AI-?503\s*:\s*Applied\s+Artificial"]),
    ("5", "AI-504", "AI Application using Open-Source Tools", "Open-Source AI", [r"AI-?504\s*:\s*Artificial\s+Intelligence\s+application"]),
    ("5", "AI-505", "Artificial Neural Network and Deep Learning (ANN&DL)", "ANN&DL", [r"AI-?505\s*:\s*Artificial\s+Neural\s+Network"]),
    ("5", "AI-506", "Web Design and Development (WDD)", "WD", [r"AI-?506\s*:\s*Web\s+Design\s+and\s+Development"]),
    ("6", "AI-601-01", "E-Commerce and Cyber Security", "E-Commerce & Cyber Security", [r"AI-?601-01\s*:\s*E-Commerce"]),
    ("6", "AI-601-02", "Concepts of IoT Devices", "IOT", [r"AI-?601-02\s*:\s*Concepts\s+of\s+IoT"]),
    ("6", "AI-601-03", "Computer Graphics", "Computer Graphics", [r"AI-?601-03\s*:\s*Computer\s+Graphics"]),
    ("6", "AI-602", "Agentic AI-Driven Business Intelligence", "Agentic AI", [r"AI-?602\s*:\s*Agentic"]),
    ("6", "AI-603", "Autonomous & Artificial General Intelligence", "AGI", [r"Unit\s*-?\s*2\s*:\s*Practical\s*:\s*Build\s+a\s+multi-agent\s+system"]),
]


def _detect_doc_type(name_lower, sample_text_lower):
    if "syllabus" in name_lower or "syallbus" in name_lower:
        return "syllabus"
    if (
        "program structure" in sample_text_lower and "course code" in sample_text_lower and "course credits" in sample_text_lower
    ):
        return "syllabus"
    if any(k in name_lower for k in ("assignment", "practical_ass", "practical ass", "th_assignment", "theory_ass", "mcqs", "5_marks")):
        return "assignment"
    if any(k in name_lower for k in ("notes", "theory_notes", "theory(notes)", "unit", "chap", "fullnotes")):
        return "notes"
    if len(sample_text_lower) > 150 and any(k in sample_text_lower for k in ("unit ", "definition", "introduction", "syntax", "algorithm")):
        return "notes"
    return "reference"


def _detect_semester(name_norm, sample_text_lower, doc_type):
    if doc_type == "syllabus":
        if "sem 1 2" in name_norm or "sem 1_2" in name_norm or ("semester i" in sample_text_lower and "semester ii" in sample_text_lower):
            return "1,2"
        if "sem 3 4" in name_norm or ("semester iii" in sample_text_lower and "semester iv" in sample_text_lower):
            return "3,4"
        if "sem 5 6" in name_norm or ("semester 5" in sample_text_lower and "semester 6" in sample_text_lower):
            return "5,6"
    m = re.search(r"\bsem(?:ester)?\s*0?([1-6])\b", name_norm)
    if m:
        return m.group(1)
    m2 = re.search(r"\bsemester\s*[-:]?\s*0?([1-6])\b", sample_text_lower[:500])
    if m2:
        return m2.group(1)
    return None


def _detect_subject(name_norm, sample_text_lower, doc_type):
    if doc_type == "syllabus":
        if "bks" in name_norm:
            return "BKS"
        return "Syllabus"
    for subj_key, pats in SUBJECT_NAME_REGEX_RULES:
        for pat in pats:
            if re.search(pat, name_norm):
                return subj_key
    sample = sample_text_lower[:800]
    for subj_key, terms in SUBJECT_CONTENT_RULES:
        for t in terms:
            if t in sample:
                return subj_key
    return None


def _detect_unit(name_norm, sample_text_lower, doc_type):
    if doc_type == "syllabus":
        return None
    m = re.search(r"\bunit\s*0?(\d)(?:\s*&\s*0?(\d))?\b", name_norm)
    if m:
        return f"{m.group(1)},{m.group(2)}" if m.group(2) else m.group(1)
    roman = {"i": "1", "ii": "2", "iii": "3", "iv": "4", "v": "5", "vi": "6"}
    mr = re.search(r"\bunit\s*(vi|iv|iii|ii|v|i)\b", name_norm)
    if mr:
        return roman[mr.group(1)]
    m2 = re.search(r"\bunit\s*[-:]?\s*0?(\d)\b", sample_text_lower[:250])
    if m2:
        return m2.group(1)
    return None


def classify_document_metadata(doc, first_chunk_text=""):
    """Determines (semester, subject, unit, doc_type) from document content + filename."""
    name_norm = re.sub(r"[._\-]+", " ", (doc.original_name or "").lower())
    sample_lower = (first_chunk_text or "").lower()
    doc_type = _detect_doc_type((doc.original_name or "").lower(), sample_lower)
    semester = _detect_semester(name_norm, sample_lower, doc_type)
    subject = _detect_subject(name_norm, sample_lower, doc_type)
    unit = _detect_unit(name_norm, sample_lower, doc_type)
    return semester, subject, unit, doc_type


def backfill_document_metadata(force=False):
    """Populates Document.(semester, subject, unit, doc_type) without re-embedding chunks."""
    q = Document.query.filter(Document.student_id.is_(None))
    if not force:
        q = q.filter(Document.doc_type.is_(None))
    docs = q.all()
    if not docs:
        return 0

    updated = 0
    for doc in docs:
        first_chunk = (
            DocumentChunk.query.filter_by(document_id=doc.id)
            .order_by(DocumentChunk.chunk_index.asc())
            .first()
        )
        first_txt = first_chunk.content if first_chunk else ""
        sem, subj, unit, dtype = classify_document_metadata(doc, first_txt)
        doc.semester = sem
        doc.subject = subj
        doc.unit = unit
        doc.doc_type = dtype
        updated += 1
    db.session.commit()
    return updated


def _extract_units_from_course_block(block_text):
    """Splits a single course syllabus section into [(unit_num, unit_title, topics_text)]."""
    unit_pat = re.compile(
        r"\bUNIT\s*[-:]?\s*0?(\d+)\s*[:\-–]\s*([^\n]{3,90})",
        flags=re.IGNORECASE,
    )
    matches = list(unit_pat.finditer(block_text))
    if not matches:
        return []

    units = []
    for idx, m in enumerate(matches):
        u_num = m.group(1)
        raw_title = re.sub(r"\s+", " ", m.group(2)).strip(" :-–.")
        # Trim trailing subtopic numbers if OCR merged title & first topic onto one line
        m_sub = re.match(r"^(.{4,65}?)\s+\d+\.\d+\b", raw_title)
        if m_sub:
            u_title = m_sub.group(1).strip()
        else:
            u_title = raw_title[:120]

        end_pos = matches[idx + 1].start() if idx + 1 < len(matches) else len(block_text)
        body = block_text[m.start():end_pos]
        # Clean OCR noise & stop at Suggested Practicals / Reference Books if next course didn't trigger
        body = re.split(r"\bReference\s+Books?\s*:|\bCourse\s+Code\s*:", body, maxsplit=1, flags=re.IGNORECASE)[0]
        body_clean = re.sub(r"\s+", " ", body).strip()
        if len(body_clean) < 35:
            continue
        units.append((u_num, u_title, body_clean[:1200]))
    return units


def build_syllabus_index(force=False):
    """
    Parses actual indexed syllabus PDFs from DocumentChunk into SyllabusTopic rows
    and computes dense embeddings only for syllabus unit entries (~70-90 rows).
    """
    if not force and SyllabusTopic.query.count() > 0:
        return SyllabusTopic.query.count()

    if force:
        SyllabusTopic.query.delete()
        db.session.commit()

    syl_docs = (
        Document.query.filter(
            Document.student_id.is_(None),
            Document.status == "processed",
            Document.doc_type == "syllabus",
        )
        .order_by(Document.id.asc())
        .all()
    )
    if not syl_docs:
        return 0

    best_units = {}  # (sem, course_code, unit_num) -> dict
    seen_texts = set()

    for doc in syl_docs:
        chunks = (
            DocumentChunk.query.filter_by(document_id=doc.id)
            .order_by(DocumentChunk.chunk_index.asc())
            .all()
        )
        if not chunks:
            continue
        full_text = "\n".join(clean_extracted_text(c.content) for c in chunks)
        text_sig = hash(full_text[:600])
        if text_sig in seen_texts:
            continue  # Skip identical Sem 1-2 syllabus copy if already parsed
        seen_texts.add(text_sig)

        # Locate real course syllabus anchors inside this PDF
        anchors = []
        for sem, code, subj_name, subj_key, patterns in SYLLABUS_COURSE_ANCHORS:
            best_pos = -1
            for pat in patterns:
                for m in re.finditer(pat, full_text, flags=re.IGNORECASE | re.DOTALL):
                    # Prefer the actual detailed syllabus occurrence (usually after overview table)
                    if m.start() > best_pos:
                        best_pos = m.start()
            if best_pos != -1:
                anchors.append((best_pos, sem, code, subj_name, subj_key))

        anchors.sort(key=lambda x: x[0])
        for idx, (pos, sem, code, subj_name, subj_key) in enumerate(anchors):
            next_pos = anchors[idx + 1][0] if idx + 1 < len(anchors) else len(full_text)
            block = full_text[pos:next_pos]
            for u_num, u_title, topics_txt in _extract_units_from_course_block(block):
                key = (sem, code, u_num)
                prev = best_units.get(key)
                if not prev or len(topics_txt) > len(prev["topics_text"]):
                    best_units[key] = {
                        "document_id": doc.id,
                        "semester": sem,
                        "course_code": code,
                        "subject": subj_name,
                        "subject_key": subj_key,
                        "unit_number": u_num,
                        "unit_title": u_title,
                        "topics_text": topics_txt,
                    }

        # Handle standalone BKS syllabus cleanly
        if "bharatiya" in full_text.lower() or "bks" in doc.original_name.lower():
            bks_txt = re.sub(r"\s+", " ", full_text).strip()[:1200]
            if bks_txt:
                best_units[("1", "BKS", "1")] = {
                    "document_id": doc.id,
                    "semester": "1",
                    "course_code": "BKS",
                    "subject": "Bharatiya Knowledge Systems (BKS)",
                    "subject_key": "BKS",
                    "unit_number": "1",
                    "unit_title": "Bharatiya Knowledge Systems (BKS)",
                    "topics_text": bks_txt,
                }

    count = 0
    for item in best_units.values():
        embed_input = f"Semester {item['semester']} {item['subject']} Unit {item['unit_number']} {item['unit_title']} {item['topics_text'][:500]}"
        emb = embed_text(embed_input)
        row = SyllabusTopic(
            document_id=item["document_id"],
            semester=item["semester"],
            course_code=item["course_code"],
            subject=item["subject"],
            subject_key=item["subject_key"],
            unit_number=item["unit_number"],
            unit_title=item["unit_title"],
            topics_text=item["topics_text"],
            embedding_json=json.dumps(emb),
            created_at=datetime.utcnow(),
        )
        db.session.add(row)
        count += 1
    db.session.commit()
    return count


def ensure_syllabus_ready():
    """Ensures document metadata and SyllabusTopic index are initialized once cleanly."""
    if Document.query.filter(Document.student_id.is_(None), Document.doc_type.is_(None)).first():
        backfill_document_metadata()
    if SyllabusTopic.query.count() == 0:
        build_syllabus_index()


def match_syllabus_topic(query):
    """
    Matches a student question against the indexed VNSGU BCA syllabus topics.
    Returns a match dict:
      {
        'semester': str,
        'course_code': str,
        'subject': str,
        'subject_key': str,
        'unit_number': str,
        'unit_title': str,
        'topics_text': str,
        'confidence': float,
        'matched_terms': list[str],
      }
    or None if no confident syllabus match exists.
    """
    ensure_syllabus_ready()
    topics = SyllabusTopic.query.all()
    if not topics:
        return None

    ql = (query or "").lower().strip()
    raw_words = [re.sub(r"[^a-z0-9]", "", w) for w in ql.split()]
    q_words = [w for w in raw_words if len(w) >= 2 and w not in RAG_STOPWORDS]
    if not q_words and not re.search(r"\b\d{3}\b", ql):
        return None

    # Expand well-known BCA abbreviations strictly for syllabus matching
    acronyms = {
        "cnn": "convolutional neural network",
        "ann": "artificial neural network",
        "rnn": "recurrent neural network",
        "ml": "machine learning",
        "ai": "artificial intelligence",
        "iot": "internet of things",
        "llm": "large language model generative ai",
        "oop": "object oriented programming",
        "oops": "object oriented programming",
        "sql": "sql database retrieval",
        "bi": "business intelligence",
        "agi": "artificial general intelligence",
        "os": "operating system",
        "dda": "digital differential analyzer scan conversion",
    }
    expanded_terms = list(q_words)
    for w in q_words:
        if w in acronyms:
            expanded_terms.extend(acronyms[w].split())
    expanded_terms = list(dict.fromkeys(expanded_terms))

    m_sem = re.search(r"\bsem(?:ester)?\s*[-:.]?\s*0?([1-6])\b", ql)
    req_sem = m_sem.group(1) if m_sem else None
    m_unit_q = re.search(r"\b(?:unit|chapter|chap|ch)\s*[-:.]?\s*0?(\d+)\b", ql)
    req_unit = m_unit_q.group(1) if m_unit_q else None
    req_codes = re.findall(r"\b(?:ai[- ]?)?(\d{3}(?:-\d{2})?)\b", ql)

    q_emb = embed_text(query + (" " + " ".join(expanded_terms) if expanded_terms else ""))
    term_pats = [(t, re.compile(rf"\b{re.escape(t)}\b")) for t in expanded_terms]
    lightweight_mode = get_embedding_model() is None
    min_sim = 0.18 if lightweight_mode else 0.40

    best = None
    best_score = 0.0

    for t in topics:
        if req_sem and t.semester != req_sem:
            continue

        unit_text_low = f"{t.subject} {t.subject_key} {t.unit_title} {t.topics_text}".lower()
        title_low = f"{t.subject} {t.subject_key} {t.unit_title}".lower()

        sim = 0.0
        if t.embedding_json:
            try:
                sim = cosine_similarity(q_emb, json.loads(t.embedding_json))
            except Exception:
                sim = 0.0

        title_hits = [w for w, pat in term_pats if pat.search(title_low)]
        body_hits = [w for w, pat in term_pats if pat.search(unit_text_low)]
        unique_hits = list(dict.fromkeys(title_hits + body_hits))

        code_hit = any(c in (t.course_code or "").lower() for c in req_codes)

        # Require meaningful topic grounding so random topics (Blockchain, Quantum, etc.) are NEVER forced
        if not code_hit:
            if sim < min_sim:
                continue
            if not unique_hits and sim < 0.64:
                continue
            generic_words = {
                "learning", "system", "systems", "data", "model", "models", "network", "networks",
                "security", "design", "programming", "python", "intelligence", "computing", "tools",
                "applications", "application", "analysis", "technology", "technologies", "algorithm",
                "algorithms", "introduction", "concept", "concepts", "basic", "basics", "fundamental",
                "fundamentals", "method", "methods", "technique", "techniques", "approach", "overview",
                "theory", "practical", "suggested", "science", "computer", "web", "development",
            }
            strong_hits = [h for h in unique_hits if h not in generic_words]
            if not strong_hits and sim < 0.60:
                continue
            # Require at least one non-generic query keyword overlap when the query itself names specific concepts
            q_specific = [w for w in q_words if w not in generic_words]
            if q_specific and not any(w in unique_hits for w in q_specific) and sim < 0.62:
                continue

        score = sim
        score += 0.14 * min(len(title_hits), 3)
        score += 0.08 * min(len(body_hits), 4)
        if code_hit:
            score += 0.60
            if "601" in req_codes and (t.course_code or "").upper() == "AI-601-01":
                score += 0.25
        if req_sem and t.semester == req_sem:
            score += 0.15
        if req_unit and (t.unit_number or "") == req_unit:
            score += 0.30

        if score > best_score:
            best_score = score
            best = {
                "syllabus_topic_id": t.id,
                "document_id": t.document_id,
                "semester": t.semester,
                "course_code": t.course_code or "",
                "subject": t.subject,
                "subject_key": t.subject_key,
                "unit_number": t.unit_number or "",
                "unit_title": t.unit_title,
                "topics_text": t.topics_text,
                "confidence": round(best_score, 3),
                "semantic_sim": round(sim, 3),
                "matched_terms": unique_hits,
            }

    # Strict confidence cutoff: do not force uncertain matches
    if not best:
        return None
    min_conf = 0.45 if lightweight_mode else 0.56
    if best["confidence"] < min_conf and not req_codes:
        return None
    return best


def retrieve_subject_notes(query, syllabus_match, top_k=6):
    """
    Retrieves study notes/assignments strictly filtered to the matched Semester & Subject.
    Never returns chunks from unrelated semesters or subjects, and excludes syllabus docs.
    Returns: (context_text, sources, relevance_level)
    """
    if not syllabus_match:
        return "", [], "none"

    sem = syllabus_match["semester"]
    subj_key = syllabus_match["subject_key"]
    req_unit = syllabus_match.get("unit_number")

    docs_q = Document.query.filter(
        Document.student_id.is_(None),
        Document.status == "processed",
        Document.doc_type != "syllabus",
        Document.subject == subj_key,
    )
    if sem:
        docs_q = docs_q.filter(Document.semester == sem)
    docs = docs_q.all()

    # Some subjects appear across two semesters (e.g., AI in Sem 1 & Sem 4); avoid cross-mixing when notes exist
    if not docs:
        return "", [], "none"

    doc_map = {d.id: d for d in docs}
    chunks = (
        DocumentChunk.query.filter(
            DocumentChunk.document_id.in_(list(doc_map.keys())),
            DocumentChunk.embedding_json.isnot(None),
        )
        .all()
    )
    if not chunks:
        return "", [], "none"

    ql = (query or "").lower()
    raw_words = [re.sub(r"[^a-z0-9]", "", w) for w in ql.split()]
    q_words = [w for w in raw_words if len(w) > 1 and w not in RAG_STOPWORDS]
    extra_terms = list(syllabus_match.get("matched_terms") or [])
    all_terms = list(dict.fromkeys(q_words + extra_terms))

    q_emb = embed_text(f"{query} {syllabus_match['subject']} {syllabus_match['unit_title']}")
    pats = [(w, re.compile(rf"\b{re.escape(w)}\b")) for w in all_terms]
    broad_terms = {"ai", "data", "system", "systems", "unit", "chapter", "notes", "note", "detail", "details", "introduction", "overview"}
    q_specific_pats = [re.compile(rf"\b{re.escape(w)}\b") for w in q_words if w not in broad_terms and not w.isdigit()]

    scored = []
    for ch in chunks:
        doc = doc_map.get(ch.document_id)
        if not doc:
            continue
        try:
            sim = cosine_similarity(q_emb, json.loads(ch.embedding_json))
        except Exception:
            sim = 0.0
        cl = ch.content.lower()
        dl = doc.original_name.lower()
        c_hits = sum(1 for _, p in pats if p.search(cl))
        d_hits = sum(1 for _, p in pats if p.search(dl))

        # Require real lexical or strong semantic match so unrelated unit notes aren't forced
        if c_hits == 0 and d_hits == 0 and sim < 0.50:
            continue
        if q_specific_pats and not any(p.search(cl) or p.search(dl) for p in q_specific_pats) and sim < 0.58:
            continue

        score = sim + 0.14 * min(c_hits, 4) + 0.18 * min(d_hits, 3)
        if req_unit and doc.unit and req_unit in doc.unit.split(","):
            score += 0.25
        if doc.doc_type == "notes":
            score += 0.10

        scored.append((score, c_hits + d_hits, ch))

    scored.sort(key=lambda x: x[0], reverse=True)
    top_scored = [x for x in scored[:top_k] if x[0] >= 0.42]
    if not top_scored:
        return "", [], "none"

    ctx_parts = []
    sources = []
    for score, hits, ch in top_scored:
        doc = doc_map[ch.document_id]
        cleaned = clean_extracted_text(ch.content)
        page_m = re.search(r"\[Page\s+(\d+)\]", cleaned)
        p_lbl = f" (Page {page_m.group(1)})" if page_m else ""
        ctx_parts.append(
            f"[Semester {doc.semester} | Subject: {doc.subject} | Unit: {doc.unit or 'N/A'} | Source: {doc.original_name}{p_lbl}]\n{cleaned}"
        )
        if not any(s.get("doc_id") == doc.id for s in sources):
            sources.append({
                "name": doc.original_name,
                "source": doc.original_name,
                "doc_id": doc.id,
                "url": f"/ai/document/{doc.id}",
                "score": round(score, 3),
                "semester": doc.semester,
                "subject": doc.subject,
                "unit": doc.unit,
            })

    max_score = top_scored[0][0]
    rel = "high" if (max_score >= 0.62 and len(ctx_parts) >= 1) else "partial"
    return "\n\n".join(ctx_parts), sources, rel


def get_semester_overview(semester):
    """
    Returns a structured overview of all subjects, course codes, units, and indexed
    documents (notes, practicals, assignments) available for a given BCA semester ('1'..'6').
    """
    sem = str(semester).strip()
    topics = SyllabusTopic.query.filter_by(semester=sem).order_by(SyllabusTopic.subject.asc(), SyllabusTopic.unit_number.asc()).all()
    docs = Document.query.filter(
        Document.student_id.is_(None),
        Document.status == "processed",
        Document.semester == sem,
    ).order_by(Document.subject.asc(), Document.original_name.asc()).all()

    subjects_map = {}
    for t in topics:
        sk = t.subject_key or re.sub(r"[^a-z0-9]+", "_", (t.subject or "").lower()).strip("_")
        entry = subjects_map.setdefault(sk, {
            "subject": t.subject,
            "subject_key": sk,
            "course_code": t.course_code or "",
            "units": [],
            "docs": [],
        })
        if t.course_code and not entry["course_code"]:
            entry["course_code"] = t.course_code
        u_lbl = f"Unit {t.unit_number}: {t.unit_title}" if t.unit_number else t.unit_title
        if u_lbl and u_lbl not in entry["units"]:
            entry["units"].append(u_lbl)

    for d in docs:
        if (d.doc_type or "") == "syllabus":
            continue
        subj_name = d.subject or "General Semester Materials"
        sk = re.sub(r"[^a-z0-9]+", "_", subj_name.lower()).strip("_")
        entry = subjects_map.setdefault(sk, {
            "subject": subj_name,
            "subject_key": sk,
            "course_code": "",
            "units": [],
            "docs": [],
        })
        entry["docs"].append({
            "id": d.id,
            "name": d.original_name,
            "doc_type": d.doc_type or "notes",
            "unit": d.unit or "",
            "url": f"/ai/document/{d.id}",
        })

    # Attach matching docs to SyllabusTopic entries when Document.subject was tagged more broadly (e.g. 'AI' or course code)
    all_non_syl_docs = [d for d in docs if (d.doc_type or "") != "syllabus"]
    subjects_list = sorted(subjects_map.values(), key=lambda x: x["subject"])
    return {
        "semester": sem,
        "subjects": subjects_list,
        "total_docs": len(all_non_syl_docs),
    }


def retrieve_all_semester_notes(semester, query="", top_k=10):
    """
    Retrieves representative study notes and practical/project materials across ALL
    subjects in the requested semester when the user chooses 'all'.
    Returns: (context_text, sources, relevance_level)
    """
    sem = str(semester).strip()
    docs = Document.query.filter(
        Document.student_id.is_(None),
        Document.status == "processed",
        Document.semester == sem,
    ).order_by(Document.subject.asc(), Document.unit.asc(), Document.id.asc()).all()

    non_syl = [d for d in docs if (d.doc_type or "") != "syllabus"] or docs
    if not non_syl:
        return "", [], "none"

    # Pick up to 2 representative docs per subject so every subject in the semester is covered
    by_subj = {}
    for d in non_syl:
        key = d.subject or "General"
        by_subj.setdefault(key, []).append(d)

    selected_docs = []
    for key in sorted(by_subj.keys()):
        selected_docs.extend(by_subj[key][:2])
    selected_docs = selected_docs[:top_k]

    ctx_parts = []
    sources = []
    for d in selected_docs:
        ch = DocumentChunk.query.filter_by(document_id=d.id).order_by(DocumentChunk.chunk_index.asc()).first()
        if not ch:
            continue
        cleaned = clean_extracted_text(ch.content)
        ctx_parts.append(
            f"[Semester {d.semester} | Subject: {d.subject or 'General'} | Unit: {d.unit or 'N/A'} | Source: {d.original_name}]\n{cleaned[:950]}"
        )
        sources.append({
            "name": d.original_name,
            "source": d.original_name,
            "doc_id": d.id,
            "url": f"/ai/document/{d.id}",
            "score": 0.85,
            "semester": d.semester,
            "subject": d.subject,
            "unit": d.unit,
        })

    if not ctx_parts:
        return "", [], "none"
    return "\n\n".join(ctx_parts), sources, "high"
