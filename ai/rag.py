import os
import re
import json
import hashlib
import zipfile
import shutil
import uuid
from extensions import db
from models import Document, DocumentChunk
from ai.embeddings import embed_text, embed_texts, cosine_similarity, get_embedding_model
from datetime import datetime

def compute_file_hash(filepath):
    """Computes SHA256 checksum of a file to detect duplicates."""
    hasher = hashlib.sha256()
    with open(filepath, 'rb') as f:
        while chunk := f.read(65536):
            hasher.update(chunk)
    return hasher.hexdigest()

def clean_extracted_text(text):
    """
    Cleans raw PDF/DOCX/web extraction artifacts (broken HTML, pilcrow symbols,
    scraping markers, teacher/publisher watermarks, broken hyphenated wraps)
    while preserving paragraph breaks, headings, and [Page N] markers.
    """
    if not text:
        return ''
    import html as html_lib
    text = html_lib.unescape(text)
    # Remove HTML tags if any leaked into text documents
    text = re.sub(r'<(?!(?:/?(?:b|i|code|pre)\b))[^>]+>', ' ', text)
    # Remove pilcrow, Private Use Area bullets, surrogate characters, and decorative emojis
    text = re.sub(r'[\ud800-\udfff]', '', text)
    text = re.sub(r'[\U00010000-\U0010ffff\u2600-\u27bf\u2b50\u2705\u2728]', ' ', text)
    text = text.replace('¶', ' ')
    text = re.sub(r'\bPAGE_ITEM:\s*', '', text)
    # Remove teacher watermarks and publisher footers
    text = re.sub(r'NOTES?\s+BY\s+(?:DR\.?|MR\.?|MS\.?|PROF\.?)[^\n.]*', ' ', text, flags=re.IGNORECASE)
    text = re.sub(r'Jump2Learn\s+Publication\s*®?\s*(?:\[[^\]]*\])?', ' ', text, flags=re.IGNORECASE)
    text = re.sub(r'\[www\.[^\]]+\]', ' ', text, flags=re.IGNORECASE)
    # Normalize PUA bullet glyphs cleanly
    text = re.sub(r'[•◦▪\uf0b7\uf0a7\uf0d8\uf0fc]', '\n- ', text)
    # Fix broken hyphenated line-wraps like "pro-\ngramming" or "pro- gramming"
    text = re.sub(r'([a-z]{2,})-\s*\n?\s*([a-z]{2,})', r'\1\2', text)
    # Remove repeated identical short header/footer lines appearing > 3 times
    lines = text.splitlines()
    line_counts = {}
    for ln in lines:
        s = ln.strip()
        if 3 <= len(s) <= 80 and not s.startswith('[Page '):
            line_counts[s] = line_counts.get(s, 0) + 1
    repeated = {s for s, cnt in line_counts.items() if cnt >= 4}
    cleaned_lines = []
    for ln in lines:
        s = ln.strip()
        if s in repeated:
            continue
        s = re.sub(r'[ \t]{2,}', ' ', s)
        cleaned_lines.append(s)
    cleaned = '\n'.join(cleaned_lines)
    cleaned = re.sub(r'\n{3,}', '\n\n', cleaned)
    return cleaned.strip()


def chunk_text(text, chunk_size=380, overlap=60):
    """
    Splits cleaned text into section- and paragraph-aware overlapping chunks (~380 words),
    preserving headings, [Page N] markers, and coherent context without mixing unrelated sections.
    """
    cleaned = clean_extracted_text(text)
    if not cleaned:
        return []

    paragraphs = [p.strip() for p in re.split(r'\n\s*\n', cleaned) if p.strip()]
    if len(paragraphs) <= 1:
        paragraphs = [ln.strip() for ln in cleaned.splitlines() if ln.strip()]

    chunks = []
    current_parts = []
    current_words = 0
    active_page = ''

    def _flush():
        nonlocal current_parts, current_words
        if not current_parts:
            return
        body = '\n\n'.join(current_parts).strip()
        if active_page and active_page not in body:
            body = f"{active_page}\n{body}"
        if body:
            chunks.append(body)
        # Keep trailing overlap words from last part
        tail_words = body.split()
        if len(tail_words) > overlap:
            overlap_txt = ' '.join(tail_words[-overlap:])
            current_parts = [overlap_txt]
            current_words = len(overlap_txt.split())
        else:
            current_parts = []
            current_words = 0

    for para in paragraphs:
        m_page = re.match(r'^(\[Page\s+\d+\])(?:\s+(.*))?$', para, flags=re.DOTALL)
        if m_page:
            # Flush before starting a new page if current chunk already has content so pages remain individually searchable
            if current_words >= 12:
                _flush()
                current_parts = []
                current_words = 0
            active_page = m_page.group(1)
            rest = (m_page.group(2) or '').strip()
            if not rest:
                continue
            para = rest

        p_words = para.split()
        # Handle very long single-block paragraphs safely
        if len(p_words) > chunk_size:
            if current_words >= 80:
                _flush()
            for i in range(0, len(p_words), chunk_size - overlap):
                sub = ' '.join(p_words[i:i + chunk_size]).strip()
                if sub:
                    prefix = f"{active_page}\n" if (active_page and active_page not in sub) else ''
                    chunks.append(prefix + sub)
            current_parts = []
            current_words = 0
            continue

        # Detect major unit/section heading to avoid mixing distinct topics into a nearly-full chunk
        is_heading = bool(re.match(r'^(?:#{1,4}\s+|Unit[- ]?\d+|Chapter[- ]?\d+|\d+\.\d+\s+[A-Z])', para))
        if is_heading and current_words >= 180:
            _flush()

        if current_words + len(p_words) > chunk_size and current_parts:
            _flush()

        current_parts.append(para)
        current_words += len(p_words)

    if current_parts:
        body = '\n\n'.join(current_parts).strip()
        if active_page and active_page not in body:
            body = f"{active_page}\n{body}"
        if body and (not chunks or body != chunks[-1]):
            chunks.append(body)

    return chunks

def extract_scanned_pdf_via_ocr(filepath):
    """
    Fallback OCR extractor for scanned image PDFs on Windows using embedded
    page images + built-in Windows.Media.Ocr.OcrEngine (offline, zero external binaries).
    """
    import subprocess
    import tempfile
    import PyPDF2

    ocr_script = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'win_ocr.ps1')
    if not os.path.exists(ocr_script):
        return ''

    try:
        extracted_images = 0
        with tempfile.TemporaryDirectory() as tmpdir:
            with open(filepath, 'rb') as f:
                reader = PyPDF2.PdfReader(f)
                for pno, page in enumerate(reader.pages):
                    res = page.get('/Resources')
                    if not res or '/XObject' not in res:
                        continue
                    xo = res['/XObject'].get_object()
                    for idx, key in enumerate(xo):
                        try:
                            obj = xo[key].get_object()
                            if obj.get('/Subtype') != '/Image':
                                continue
                            w = int(obj.get('/Width', 0))
                            h = int(obj.get('/Height', 0))
                            if w < 300 or h < 300:
                                continue  # Skip small logos / scanner watermarks
                            flt = str(obj.get('/Filter', ''))
                            if 'DCTDecode' in flt:
                                out_img = os.path.join(tmpdir, f'page_{pno+1:04d}_{idx}.jpg')
                                with open(out_img, 'wb') as imgf:
                                    imgf.write(obj.get_data())
                                extracted_images += 1
                            else:
                                # Attempt generic raw image reconstruction via PIL
                                from PIL import Image
                                cs = str(obj.get('/ColorSpace', ''))
                                mode = 'RGB' if 'RGB' in cs else ('L' if 'Gray' in cs else None)
                                if mode:
                                    img = Image.frombytes(mode, (w, h), obj.get_data())
                                    out_img = os.path.join(tmpdir, f'page_{pno+1:04d}_{idx}.png')
                                    img.save(out_img)
                                    extracted_images += 1
                        except Exception:
                            continue

            if extracted_images == 0:
                return ''

            proc = subprocess.run(
                ['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', ocr_script, '-FolderPath', tmpdir],
                capture_output=True,
                text=True,
                encoding='utf-8',
                errors='ignore',
                timeout=120
            )
            return (proc.stdout or '').strip()
    except Exception as e:
        print(f"Windows OCR fallback warning on {filepath}: {e}")
        return ''


def extract_text_from_file(filepath, file_type):
    """Extracts and cleans plain text from PDF, DOCX, and TXT files (preserving [Page N] markers & OCR fallback)."""
    file_type = file_type.lower().strip('.')
    if file_type in ('txt', 'md', 'csv', 'log'):
        for encoding in ['utf-8', 'latin-1', 'cp1252']:
            try:
                with open(filepath, 'r', encoding=encoding, errors='ignore') as f:
                    return clean_extracted_text(f.read())
            except Exception:
                continue
        return ''
    elif file_type == 'pdf':
        try:
            import PyPDF2
            text_parts = []
            with open(filepath, 'rb') as f:
                reader = PyPDF2.PdfReader(f)
                total_pages = len(reader.pages)
                for idx, page in enumerate(reader.pages):
                    try:
                        extracted = (page.extract_text() or '').strip()
                        if extracted:
                            text_parts.append(f"[Page {idx + 1}]\n{extracted}")
                    except Exception as pe:
                        print(f"Warning: page {idx+1}/{total_pages} extraction error: {pe}")
            combined = '\n\n'.join(text_parts).strip()
            # If PDF is scanned (very little or no selectable text), run built-in OCR fallback
            if len(re.sub(r'\[Page \d+\]', '', combined).strip()) < 50:
                ocr_text = extract_scanned_pdf_via_ocr(filepath)
                if ocr_text and len(ocr_text.strip()) > len(combined):
                    return clean_extracted_text(ocr_text)
            return clean_extracted_text(combined)
        except Exception as e:
            print(f"PDF extraction error on {filepath}: {e}")
            return ''
    elif file_type == 'docx':
        try:
            from docx import Document as DocxDocument
            doc = DocxDocument(filepath)
            paragraphs = []
            for p in doc.paragraphs:
                txt = p.text.strip()
                if not txt:
                    continue
                style_name = (p.style.name or '').lower() if p.style else ''
                if 'heading' in style_name:
                    paragraphs.append(f"## {txt}")
                else:
                    paragraphs.append(txt)
            for table in doc.tables:
                table_rows = []
                for row in table.rows:
                    row_text = ' | '.join(cell.text.strip() for cell in row.cells if cell.text.strip())
                    if row_text:
                        table_rows.append(row_text)
                if table_rows:
                    paragraphs.append('\n'.join(table_rows))
            return clean_extracted_text('\n\n'.join(paragraphs))
        except Exception as e:
            print(f"DOCX extraction error on {filepath}: {e}")
            return ''
    elif file_type == 'pptx':
        try:
            from pptx import Presentation
            prs = Presentation(filepath)
            slide_parts = []
            for idx, slide in enumerate(prs.slides, start=1):
                lines = []
                for shape in slide.shapes:
                    if shape.has_text_frame:
                        for p in shape.text_frame.paragraphs:
                            txt = p.text.strip()
                            if txt:
                                lines.append(txt)
                    if shape.has_table:
                        for row in shape.table.rows:
                            row_text = ' | '.join(cell.text.strip() for cell in row.cells if cell.text.strip())
                            if row_text:
                                lines.append(row_text)
                if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
                    notes_txt = slide.notes_slide.notes_text_frame.text.strip()
                    if notes_txt:
                        lines.append(f"Speaker Notes: {notes_txt}")
                if lines:
                    slide_parts.append(f"[Page {idx} - Slide {idx}]\n" + '\n'.join(lines))
            return clean_extracted_text('\n\n'.join(slide_parts))
        except Exception as e:
            print(f"PPTX extraction error on {filepath}: {e}")
            return ''
    return ''

def process_document(doc_id, filepath, file_type):
    """
    Parses a document, extracts text, chunks it, generates vector embeddings,
    and saves chunks with embeddings into SQLite.
    """
    doc = Document.query.get(doc_id)
    if not doc:
        return False, "Document record not found"
    
    try:
        text = extract_text_from_file(filepath, file_type)
        if not text or not text.strip():
            if file_type == 'pdf':
                doc.status = 'scanned_image'
                db.session.commit()
                return False, "Scanned image or handwritten PDF (contains no selectable digital text)."
            else:
                doc.status = 'empty'
                db.session.commit()
                return False, "No readable text found in document."
        
        chunks = chunk_text(text)
        if not chunks:
            doc.status = 'error'
            db.session.commit()
            return False, "Document was empty or produced 0 text chunks."
        
        embeddings = embed_texts(chunks)
        
        # Clean any prior chunks for this document
        DocumentChunk.query.filter_by(document_id=doc_id).delete()
        
        for i, (chunk, embedding) in enumerate(zip(chunks, embeddings)):
            dc = DocumentChunk(
                document_id=doc_id,
                chunk_index=i,
                content=chunk,
                embedding_json=json.dumps(embedding) if embedding else None,
                created_at=datetime.utcnow()
            )
            db.session.add(dc)
        
        doc.status = 'processed'
        doc.chunk_count = len(chunks)
        db.session.commit()
        try:
            if not doc.student_id:
                from ai.syllabus_rag import classify_document_metadata, build_syllabus_index
                sem, subj, unit, dtype = classify_document_metadata(doc, text[:1000])
                doc.semester = sem
                doc.subject = subj
                doc.unit = unit
                doc.doc_type = dtype
                db.session.commit()
                if dtype == 'syllabus':
                    build_syllabus_index(force=True)
        except Exception as meta_err:
            print("Metadata classification note:", meta_err)
        print(f"Successfully processed Document ID {doc_id} ('{doc.original_name}'): {len(chunks)} chunks embedded.")
        return True, f"Successfully processed {len(chunks)} chunks."
    
    except Exception as e:
        doc.status = 'error'
        db.session.commit()
        return False, f"Document processing failed: {str(e)}"

def process_zip_file(zip_filepath, extract_to_folder=None):
    """
    Safely unpacks a ZIP archive containing assignments, syllabus, or course notes,
    extracts all supported documents (PDF, DOCX, TXT), and indexes them into the RAG vector store.
    Intelligently ignores virtualenvs, site-packages, git checkpoints, and temp files.
    Returns: list of dicts with extraction and indexing results for each document.
    """
    from flask import current_app
    if extract_to_folder is None:
        extract_to_folder = current_app.config.get('UPLOAD_FOLDER')
    
    allowed_doc_exts = {'pdf', 'docx', 'txt'}
    skip_patterns = [
        'venv', 'site-packages', 'node_modules', '.git', '.ipynb_checkpoints',
        '__pycache__', 'dist-info', 'egg-info', '/lib/', '/include/', '/bin/',
        '__macosx', '~$', '.ds_store'
    ]
    results = []
    
    if not zipfile.is_zipfile(zip_filepath):
        return results
    
    with zipfile.ZipFile(zip_filepath, 'r') as zf:
        for member in zf.infolist():
            # Skip directories
            if member.is_dir():
                continue
            
            raw_path_lower = member.filename.lower()
            if any(skip in raw_path_lower for skip in skip_patterns):
                continue
            
            raw_fname = os.path.basename(member.filename)
            if not raw_fname or '.' not in raw_fname:
                continue
            
            ext = raw_fname.rsplit('.', 1)[1].lower()
            if ext not in allowed_doc_exts:
                continue
            
            # Format clean identifiable document name
            # Remove duplicated top folders like "SEM-04/SEM-04/..."
            clean_rel = member.filename.replace('\\', '/').strip('/')
            parts = [p for p in clean_rel.split('/') if p]
            # Deduplicate consecutive identical folder names
            dedup_parts = []
            for p in parts:
                if not dedup_parts or p != dedup_parts[-1]:
                    dedup_parts.append(p)
            clean_name = " - ".join(dedup_parts)
            
            # Check if document already exists and is successfully processed
            existing = Document.query.filter_by(original_name=clean_name).first()
            if existing and existing.status == 'processed' and existing.chunk_count > 0:
                continue  # Already indexed, skip to keep sync super fast
            
            unique_name = f"{uuid.uuid4()}_{raw_fname}"
            target_path = os.path.join(extract_to_folder, unique_name)
            
            # Safe extraction
            try:
                with zf.open(member) as src, open(target_path, 'wb') as dst:
                    shutil.copyfileobj(src, dst)
            except Exception as e:
                results.append({'name': clean_name, 'success': False, 'message': f'Extraction failed: {str(e)}'})
                continue
            
            if existing:
                doc = existing
                old_path = os.path.join(extract_to_folder, doc.filename)
                if os.path.exists(old_path) and old_path != target_path:
                    try:
                        os.remove(old_path)
                    except Exception:
                        pass
                doc.filename = unique_name
                doc.file_type = ext
                doc.status = 'processing'
                doc.uploaded_at = datetime.utcnow()
            else:
                doc = Document(
                    filename=unique_name,
                    original_name=clean_name,
                    file_type=ext,
                    status='processing',
                    uploaded_at=datetime.utcnow()
                )
                db.session.add(doc)
            db.session.commit()
            
            success, msg = process_document(doc.id, target_path, ext)
            results.append({
                'name': clean_name,
                'success': success,
                'chunks': doc.chunk_count if success else 0,
                'message': msg
            })
            
    return results

def sync_knowledge_base_folder(folder_path=None):
    """
    Scans the dedicated knowledge_base folder and automatically indexes
    any new or unindexed PDF, DOCX, TXT documents or unpacks ZIP archives.
    Prevents duplicate indexing using original filename matching.
    """
    from flask import current_app
    if folder_path is None:
        folder_path = current_app.config.get('KNOWLEDGE_BASE_FOLDER')
    
    if not folder_path or not os.path.exists(folder_path):
        return []
    
    allowed = current_app.config.get('ALLOWED_EXTENSIONS', {'pdf', 'docx', 'txt', 'zip'})
    processed_docs = []
    
    for fname in os.listdir(folder_path):
        fpath = os.path.join(folder_path, fname)
        if not os.path.isfile(fpath):
            continue
        
        if '.' not in fname:
            continue
        ext = fname.rsplit('.', 1)[1].lower()
        if ext not in allowed:
            continue
        
        # If it's a zip archive dropped in knowledge_base, extract and process all documents inside it
        if ext == 'zip':
            zip_results = process_zip_file(fpath, extract_to_folder=folder_path)
            processed_docs.extend(zip_results)
            continue
        
        # Check if already indexed and processed
        existing = Document.query.filter_by(original_name=fname).first()
        if existing and existing.status == 'processed' and existing.chunk_count > 0:
            continue  # Already processed, avoid duplicate chunks
        
        # If record exists but errored or pending, reuse it; else create new
        if not existing:
            doc = Document(
                filename=fname,
                original_name=fname,
                file_type=ext,
                status='processing',
                uploaded_at=datetime.utcnow()
            )
            db.session.add(doc)
            db.session.commit()
        else:
            doc = existing
            doc.status = 'processing'
            db.session.commit()
        
        success, msg = process_document(doc.id, fpath, ext)
        processed_docs.append({'name': fname, 'success': success, 'message': msg})
    
    return processed_docs

SHORT_FORM_EXPANSIONS = {
    'ml': ['machine learning', 'machine learing', 'supervised', 'unsupervised'],
    'os': ['operating system', 'operating systems', 'process', 'deadlock', 'scheduling'],
    'aimdd': ['aimdd', 'apriori', 'fp growth', 'association rule', 'data mining'],
    'wd': ['web design', 'web development', 'html', 'css', 'javascript'],
    'fml': ['fml', 'foundations of machine learning'],
    'aiot': ['aiot', 'iot', 'internet of things', 'sensors'],
    'iot': ['iot', 'internet of things', 'aiot', 'sensors'],
    'bnta': ['bnta', 'network technology', 'osi', 'ip addressing', 'network topology'],
    'nt': ['network technology', 'bnta', 'osi', 'tcp'],
    'flos': ['flos', 'linux', 'unix', 'shell script', 'umask', 'chown'],
    'ann': ['ann', 'ann&dl', 'artificial neural', 'neural network'],
    'dl': ['dl', 'ann&dl', 'deep learning', 'neural network'],
    'anndl': ['ann&dl', 'neural network', 'deep learning'],
    'ai': ['artificial intelligence', 'intelligent agent'],
    'aiopd': ['aiopd', 'oops', 'data structures', 'python'],
    'bks': ['bharatiya knowledge systems', 'bks'],
    'cppm': ['cppm', 'computer programming', 'programming methodology'],
    'dpa': ['dpa', 'data processing and analysis'],
    'dra': ['dra', 'data retrieval and analysis', 'sql', 'index'],
    'osb': ['organizational structure', 'behaviour', 'management', 'leadership'],
    'py': ['python'],
    'psp': ['programming skills using python', 'python'],
    'dbms': ['database', 'sql', 'dra', 'normalization'],
    'sql': ['sql', 'dra', 'index', 'database'],
    'oop': ['object oriented', 'java', 'oops', 'aiopd'],
    'oops': ['object oriented', 'java', 'oops', 'aiopd'],
    'cs': ['cyber security', 'e-commerce'],
    'ecomm': ['e-commerce', 'cyber security'],
    'rprog': ['r programing', 'r progarmming', 'r programming']
}

COURSE_CODE_MAP = {
    '601': {'subject': 'E-Commerce and Cyber Security', 'sem': '6', 'aliases': ['e-commerce', 'cyber security', 'e-commerce and cyber security', 'electronic commerce']},
    '601-01': {'subject': 'E-Commerce and Cyber Security', 'sem': '6', 'aliases': ['e-commerce', 'cyber security', 'electronic commerce']},
    '601-02': {'subject': 'Concepts of IoT Devices', 'sem': '6', 'aliases': ['concepts of iot devices', 'iot devices', 'aiot', 'sensors']},
    '601-03': {'subject': 'Computer Graphics', 'sem': '6', 'aliases': ['computer graphics', 'scan conversion', 'bresenham', 'dda']},
    '602': {'subject': 'Agentic AI-Driven Business Intelligence', 'sem': '6', 'aliases': ['agentic ai', 'business intelligence', 'conversational bi']},
    '603': {'subject': 'Autonomous & Artificial General Intelligence', 'sem': '6', 'aliases': ['autonomous', 'artificial general intelligence', 'agi']},
    '501': {'subject': 'Fundamentals of Linux Operating System (FLOS)', 'sem': '5', 'aliases': ['flos', 'linux', 'unix', 'shell script']},
    '502': {'subject': 'Basics of Network Technology Applications (BNTA)', 'sem': '5', 'aliases': ['bnta', 'network technology', 'osi', 'ip addressing']},
    '503': {'subject': 'Applied AI: Model Development and Deployment (AIMDD)', 'sem': '5', 'aliases': ['aimdd', 'apriori', 'fp growth', 'model development']},
    '504': {'subject': 'AI Application using Open-Source Tools (AIoT)', 'sem': '5', 'aliases': ['aiot', 'open source tools']},
    '505': {'subject': 'Artificial Neural Network and Deep Learning (ANN&DL)', 'sem': '5', 'aliases': ['ann&dl', 'neural network', 'deep learning']},
    '506': {'subject': 'Web Design and Development (WDD)', 'sem': '5', 'aliases': ['wdd', 'wd', 'web design', 'javascript', 'html']},
    '403': {'subject': 'Java Programming Language', 'sem': '4', 'aliases': ['java', 'java programming']},
    '404': {'subject': 'Machine Learning and Data Visualization', 'sem': '4', 'aliases': ['machine learning', 'ml', 'data visualization']},
    '405': {'subject': 'Applied AI with Open-Source Development Tools', 'sem': '4', 'aliases': ['aiot', 'open-source development']},
    '202': {'subject': 'Organizational Structure and Behaviour', 'sem': '2', 'aliases': ['organizational structure', 'behaviour', 'osb']},
    '203': {'subject': 'Operating System', 'sem': '2', 'aliases': ['operating system', 'operating systems']},
    '204': {'subject': 'Programming Skills using Python', 'sem': '2', 'aliases': ['programming skills using python', 'python']},
    '205': {'subject': 'Data Retrieval and Analysis (DRA)', 'sem': '2', 'aliases': ['data retrieval', 'dra', 'sql', 'database']},
    '101': {'subject': 'Computer Programming & Programming Methodology (CPPM)', 'sem': '1', 'aliases': ['cppm', 'programming methodology']},
    '102': {'subject': 'Introduction to Artificial Intelligence', 'sem': '1', 'aliases': ['introduction to artificial intelligence']},
    '103': {'subject': 'Data Processing and Analysis (DPA)', 'sem': '1', 'aliases': ['dpa', 'data processing and analysis']},
}


def extract_subject_intent(query):
    """
    Parses whether the user wants full STUDY NOTES (vs syllabus), any subject code
    like 601 / 503 / 204, semester number, unit number, and resolved subject aliases.
    """
    ql = (query or '').lower().strip()
    has_syllabus_word = any(w in ql for w in ('syllabus', 'syallbus', 'sylabbus', 'sylabus', 'subject list', 'subjects list', 'credit', 'credits', 'exam pattern', 'paper style'))
    notes_triggers = ('note', 'notes', 'banakar', 'banao', 'bnakar', 'prepare notes', 'generate notes', 'make notes', 'study material', 'extract', 'unit ', 'unit-', 'summary of')
    has_notes_trigger = any(t in ql for t in notes_triggers)
    is_notes_request = has_notes_trigger
    is_explicit_syllabus = has_syllabus_word and not has_notes_trigger
    has_pasted_syllabus = is_notes_request and (
        len(query or '') > 110 or (query or '').count('\n') >= 2 or bool(re.search(r'\b(1\.1|2\.1|3\.1|module\s*\d)\b', ql))
    )

    codes = re.findall(r'\b(?:ai|a1)?[- ]?(\d{3}(?:-\d{2})?)\b', ql)
    resolved_subjects = []
    aliases = []
    sem_hint = None
    for code in codes:
        info = COURSE_CODE_MAP.get(code) or COURSE_CODE_MAP.get(code.split('-')[0])
        if info:
            resolved_subjects.append(info['subject'])
            aliases.extend(info['aliases'])
            sem_hint = sem_hint or info['sem']

    m_sem = re.search(r'\bsem(?:ester)?\s*[-:.]?\s*0?([1-6])\b|\b([1-6])(?:st|nd|rd|th)?\s*sem(?:ester)?\b', ql)
    if m_sem:
        sem_hint = m_sem.group(1) or m_sem.group(2)

    m_unit = re.search(r'\b(?:unit|chapter|chap|ch)\s*[-:.]?\s*(\d+)\b', ql)
    requested_unit = m_unit.group(1) if m_unit else None

    return {
        'is_notes_request': is_notes_request,
        'is_syllabus_request': is_explicit_syllabus,
        'has_pasted_syllabus': has_pasted_syllabus,
        'matched_codes': codes,
        'resolved_subjects': list(dict.fromkeys(resolved_subjects)),
        'aliases': list(dict.fromkeys(aliases)),
        'sem_num': sem_hint,
        'requested_unit': requested_unit,
    }


def extract_syllabus_topics_for_subject(query, intent=None):
    """
    Internal helper used ONLY when Knowledge Base lacks notes files for a requested
    subject/code: extracts the syllabus unit headings internally so the AI/web search
    can generate comprehensive explanatory study notes rather than dumping raw syllabus.
    """
    intent = intent or extract_subject_intent(query)
    syl_docs = Document.query.filter(Document.original_name.ilike('%syllabus%')).all()
    if not syl_docs:
        return ''

    target_terms = list(intent.get('aliases') or []) + list(intent.get('matched_codes') or [])
    matched_chunks = []
    for doc in syl_docs:
        if intent.get('sem_num') and intent['sem_num'] not in re.findall(r'\d+', doc.original_name):
            continue
        chunks = DocumentChunk.query.filter_by(document_id=doc.id).order_by(DocumentChunk.chunk_index).all()
        for c in chunks:
            cl = c.content.lower()
            if target_terms:
                if any(t.lower() in cl for t in target_terms):
                    matched_chunks.append(c.content)
            elif 'unit' in cl:
                matched_chunks.append(c.content)
            if len(matched_chunks) >= 3:
                break
        if matched_chunks:
            break
    return '\n\n'.join(matched_chunks[:3])


def _expand_query_with_short_forms(query_lower, query_words, intent=None):
    """Expands BCA subject short forms (ml, os, aimdd, wd, flos) and subject codes (601, 503, etc.)."""
    extra_phrases = []
    matched_abbrevs = []
    for w in query_words:
        if w in SHORT_FORM_EXPANSIONS:
            matched_abbrevs.append(w)
            extra_phrases.extend(SHORT_FORM_EXPANSIONS[w])
    if intent and intent.get('aliases'):
        extra_phrases.extend(intent['aliases'])
    if intent and intent.get('resolved_subjects'):
        for subj in intent['resolved_subjects']:
            extra_phrases.append(subj.lower())
    if re.search(r'\br\b', query_lower) and any(k in query_lower for k in ('program', 'notes', 'assignment', 'sem')):
        matched_abbrevs.append('r')
        extra_phrases.extend(['r programing', 'r progarmming'])
    seen = set()
    unique_phrases = []
    for p in extra_phrases:
        if p not in seen:
            seen.add(p)
            unique_phrases.append(p)
    return matched_abbrevs, unique_phrases

def _doc_matches_sem(doc, sem_num):
    """Returns False if doc title explicitly specifies a different semester than sem_num."""
    if not sem_num or not doc:
        return True
    doc_norm = re.sub(r'[._\-&]+', ' ', doc.original_name.lower())
    doc_sems = re.findall(r'\bsem(?:ester)?\s*0?([1-6])\b', doc_norm)
    if not doc_sems:
        m_rng = re.search(r'\bsem(?:ester)?\s*([1-6])\s+([1-6])\b', doc_norm)
        if m_rng:
            doc_sems = [m_rng.group(1), m_rng.group(2)]
    return not doc_sems or (sem_num in doc_sems)


RAG_STOPWORDS = {
    'what', 'wht', 'wat', 'who', 'whom', 'whose', 'when', 'where', 'why', 'which',
    'is', 'are', 'was', 'were', 'am', 'be', 'been', 'being', 'the', 'a', 'an', 'in', 'on', 'at', 'of', 'to', 'for', 'from', 'by', 'and', 'or',
    'explain', 'define', 'definition', 'give', 'write', 'make', 'prepare', 'create', 'generate', 'draw',
    'short', 'note', 'notes', 'detail', 'detailed', 'brief', 'summary', 'summarize', 'summarise', 'overview',
    'marks', 'mark', 'compare', 'difference', 'differences', 'between', 'vs', 'versus', 'with', 'without',
    'advantage', 'advantages', 'disadvantage', 'disadvantages', 'limitation', 'limitations', 'pros', 'cons',
    'type', 'types', 'kind', 'kinds', 'step', 'steps', 'how', 'does', 'do', 'did', 'working', 'work',
    'tell', 'about', 'abt', 'me', 'my', 'your', 'our', 'this', 'that', 'these', 'those', 'it', 'its', 'they', 'them',
    'can', 'you', 'could', 'would', 'should', 'please', 'plz', 'pls', 'know', 'bca', 'ncsc', 'college',
    'unit', 'chapter', 'topic', 'questions', 'question', 'assignment', 'assignments', 'exam', 'ready',
    'diagram', 'diagrams', 'flowchart', 'table', 'format', 'download', 'pdf', 'txt', 'doc', 'file', 'document', 'documents',
    'uploaded', 'attached', 'attachment', 'page', 'pg', 'mention', 'mentioned', 'include', 'including', 'example', 'examples',
    'main', 'point', 'points', 'key', 'important', 'content', 'contents', 'read', 'entire', 'whole',
    'india', 'indian', 'pm', 'cm', 'prime', 'minister', 'chief', 'president', 'current', 'latest', 'today', 'todays',
    'news', 'weather', 'gujarat', 'modi', 'narendra',
    'yeh', 'ye', 'woh', 'wo', 'iska', 'iski', 'iske', 'isko', 'uska', 'uski', 'uske', 'isme', 'isma', 'issme', 'ish', 'iss', 'kiska', 'kiski', 'kiske', 'likha', 'samjhao', 'samjha',
    'ki', 'ke', 'ka', 'ko', 'se', 'seh', 'ma', 'me', 'mein', 'banakar', 'banao', 'bnakar', 'doh', 'do', 'dedo', 'extract',
    'karke', 'karka', 'chahiye', 'mujhe', 'batao', 'btao', 'bata', 'agar', 'user', 'hai', 'haii', 'kya', 'kyaa', 'dekho', 'padho', 'karo', 'kro',
    'sem', 'semester', 'subject', 'subjects', 'paper', 'papers', 'code',
    'syllabus', 'syallbus', 'sylabbus', 'sylabus', 'dena', 'par', 'dono', 'text'
}


def retrieve_context_with_meta(query, top_k=6, exclude_syllabus=False, doc_ids=None, target_page=None):
    """
    Hybrid retrieval across processed DocumentChunks with strict relevance gating.
    Supports:
      - doc_ids: restrict search strictly to specific uploaded/selected document IDs
      - target_page: prioritize chunks matching [Page N]
    Returns: (combined_context_text, list_of_sources, relevance_level)
      where relevance_level is 'high' | 'partial' | 'none'.
    """
    intent = extract_subject_intent(query)
    query_lower = (query or '').lower().strip()
    raw_words = [re.sub(r'[^a-z0-9.]', '', w).strip('.') for w in query_lower.split()]
    query_words = [w for w in raw_words if len(w) > 1 and w not in RAG_STOPWORDS]

    # For explicit uploaded-document summary / overview / page queries with few content keywords
    broad_phrases = (
        'summarize', 'summarise', 'summary', 'explain this', 'describe this', 'read this', 'read it',
        'read the', 'what is in', 'what is inside', 'whats in', "what's in", 'main points', 'key points',
        'important points', 'important topics', 'important questions', 'make notes', 'prepare notes',
        'create notes', 'generate notes', 'notes from', 'overview of', 'about this', 'tell me about',
        'analyze', 'analyse', 'isme kya', 'ish doc', 'iss doc', 'ma kya', 'me kya', 'kya hai',
        'samjhao', 'explain the pdf', 'explain the doc', 'explain the document', 'explain attached',
        'explain uploaded',
    )
    is_broad_doc_overview = bool(doc_ids) and (
        target_page is not None
        or not query_words
        or any(k in query_lower for k in broad_phrases)
    )

    if not query_words and not is_broad_doc_overview and not intent.get('matched_codes'):
        return '', [], 'none'

    matched_abbrevs, expanded_phrases = _expand_query_with_short_forms(query_lower, query_words, intent=intent)
    embedding_query = query if not expanded_phrases else (query + ' ' + ' '.join(expanded_phrases[:8]))
    query_embedding = embed_text(embedding_query)

    topic_phrase = ' '.join(query_words) if len(query_words) >= 2 else ''
    effective_words = [w for w in query_words if not (w in intent['matched_codes'] and expanded_phrases)]
    if not effective_words:
        effective_words = query_words
    word_patterns = [(w, re.compile(rf'\b{re.escape(w)}\b')) for w in effective_words]
    exp_patterns = [(p, re.compile(rf'\b{re.escape(p)}\b')) for p in expanded_phrases]
    abbrev_patterns = [(a, re.compile(rf'\b{re.escape(a)}\b')) for a in matched_abbrevs]

    chunk_q = DocumentChunk.query.filter(DocumentChunk.embedding_json.isnot(None))
    if doc_ids:
        chunk_q = chunk_q.filter(DocumentChunk.document_id.in_(list(doc_ids)))
    chunks = chunk_q.all()
    if not chunks:
        ctx, srcs = keyword_search(query, exclude_syllabus=exclude_syllabus, doc_ids=doc_ids, target_page=target_page)
        return ctx, srcs, ('partial' if ctx else 'none')

    if doc_ids:
        docs_map = {d.id: d for d in Document.query.filter(Document.id.in_(list(doc_ids))).all()}
    else:
        # Exclude private student-uploaded documents from general college KB searches
        docs_map = {d.id: d for d in Document.query.filter(Document.student_id.is_(None)).all()}

    # Direct page / broad summary handling for explicitly uploaded documents
    if doc_ids and is_broad_doc_overview:
        selected = []
        if target_page is not None:
            page_pat = re.compile(rf'\[Page\s+{target_page}\b', re.IGNORECASE)
            selected = [c for c in chunks if page_pat.search(c.content)]
        if not selected:
            # Spread evenly across uploaded document chunks in reading order
            ordered = sorted(chunks, key=lambda c: (c.document_id, c.chunk_index))
            step = max(1, len(ordered) // max(top_k, 1))
            selected = ordered[::step][:top_k]
        context_parts = []
        sources = []
        for c in selected[:top_k]:
            doc = docs_map.get(c.document_id)
            if not doc:
                continue
            cleaned_chunk = clean_extracted_text(c.content)
            if target_page is not None:
                # Isolate strictly the requested page slice if multiple pages shared a chunk
                m_slice = re.search(
                    rf'(\[Page\s+{target_page}\][\s\S]*?)(?=\[Page\s+\d+\]|\Z)',
                    cleaned_chunk,
                    flags=re.IGNORECASE,
                )
                if m_slice:
                    cleaned_chunk = m_slice.group(1).strip()
            page_m = re.search(r'\[Page\s+(\d+)\]', cleaned_chunk)
            p_label = f" (Page {page_m.group(1)})" if page_m else ""
            context_parts.append(f"[Document: {doc.original_name}{p_label}]\n{cleaned_chunk}")
            if not any(s.get('doc_id') == doc.id for s in sources):
                sources.append({
                    'name': doc.original_name,
                    'source': doc.original_name,
                    'doc_id': doc.id,
                    'url': f'/ai/document/{doc.id}',
                    'score': 0.95,
                })
        return '\n\n'.join(context_parts), sources, ('high' if context_parts else 'none')

    scored = []
    for chunk in chunks:
        try:
            doc = docs_map.get(chunk.document_id)
            if not doc:
                continue
            if exclude_syllabus and 'syllabus' in doc.original_name.lower():
                continue
            if not doc_ids and not _doc_matches_sem(doc, intent.get('sem_num')):
                continue

            chunk_embedding = json.loads(chunk.embedding_json)
            sim = cosine_similarity(query_embedding, chunk_embedding)
            score = sim
            content_lower = chunk.content.lower()

            content_hits = sum(1 for _, pat in word_patterns if pat.search(content_lower))
            exp_content_hits = sum(1 for _, pat in exp_patterns if pat.search(content_lower))
            if content_hits > 0:
                score += 0.16 * content_hits
            if exp_content_hits > 0:
                score += 0.15 * min(exp_content_hits, 4)
            if topic_phrase and re.search(rf'\b{re.escape(topic_phrase)}\b', content_lower):
                score += 0.35

            if target_page is not None and re.search(rf'\[Page\s+{target_page}\b', chunk.content, re.IGNORECASE):
                score += 0.65

            title_hits = 0
            exp_title_hits = 0
            title_lower = doc.original_name.lower()
            norm_title = re.sub(r'[._\-&]+', ' ', title_lower)
            title_hits = sum(1 for _, pat in word_patterns if pat.search(norm_title))
            exp_title_hits = sum(1 for _, pat in exp_patterns if pat.search(norm_title))
            abbrev_title_hits = sum(1 for _, pat in abbrev_patterns if pat.search(norm_title))
            if title_hits > 0:
                score += 0.22 * title_hits
            if abbrev_title_hits > 0:
                score += 0.35 * abbrev_title_hits
            if exp_title_hits > 0:
                score += 0.35 * min(exp_title_hits, 3)

            if intent.get('requested_unit') and re.search(rf'\bunit\s*0?{intent["requested_unit"]}\b', norm_title):
                score += 0.45

            if any(w in query_lower for w in ['assignment', 'assignments', 'practical']) and 'assignment' in title_lower:
                score += 0.20
            if intent['is_notes_request'] and any(k in title_lower for k in ('note', 'unit', 'theory')):
                score += 0.18
            if not exclude_syllabus and intent['is_syllabus_request'] and 'syllabus' in title_lower:
                score += 0.30

            for s_num in ['1', '2', '3', '4', '5', '6']:
                if f"sem {s_num}" in query_lower or f"sem-{s_num}" in query_lower or f"semester {s_num}" in query_lower or intent.get('sem_num') == s_num:
                    if re.search(rf'\bsem(?:ester)?\s*(?:\d+\s+)*0?{s_num}\b', norm_title):
                        score += 0.45

            lexical_hits = content_hits + title_hits + exp_content_hits + exp_title_hits
            if not doc_ids and intent.get('aliases') and (exp_content_hits + exp_title_hits) == 0:
                continue
            if effective_words and lexical_hits == 0:
                min_doc_sim = 0.22 if get_embedding_model() is None else 0.42
                if not doc_ids or sim < min_doc_sim:
                    continue

            # Strict term-coverage check for general KB; relaxed for explicit user-attached files
            if not doc_ids and effective_words and len(effective_words) >= 2 and not expanded_phrases:
                unique_matched = sum(
                    1 for _, pat in word_patterns
                    if pat.search(content_lower) or pat.search(norm_title)
                )
                coverage = unique_matched / len(effective_words)
                if coverage < 0.50:
                    continue
            else:
                coverage = 1.0 if lexical_hits > 0 else 0.5

            scored.append((score, coverage, chunk))
        except Exception:
            continue

    scored.sort(key=lambda x: x[0], reverse=True)

    if intent['is_notes_request'] and not intent.get('requested_unit') and len(scored) > top_k:
        picked = []
        per_doc_count = {}
        for item in scored:
            did = item[2].document_id
            if per_doc_count.get(did, 0) < 2:
                picked.append(item)
                per_doc_count[did] = per_doc_count.get(did, 0) + 1
                if len(picked) >= top_k:
                    break
        if len(picked) < top_k:
            picked_ids = {id(x[2]) for x in picked}
            for item in scored:
                if id(item[2]) not in picked_ids:
                    picked.append(item)
                    if len(picked) >= top_k:
                        break
        top_chunks = picked
    else:
        top_chunks = scored[:top_k]

    # Minimum relevance threshold (0.28 prevents weak hash collisions from contaminating answers)
    min_score = 0.28
    context_parts = []
    sources = []
    max_score = 0.0
    max_cov = 0.0

    for score, cov, chunk in top_chunks:
        if score >= min_score:
            max_score = max(max_score, score)
            max_cov = max(max_cov, cov)
            doc = docs_map.get(chunk.document_id)
            cleaned_chunk = clean_extracted_text(chunk.content)
            if doc:
                page_m = re.search(r'\[Page\s+(\d+)\]', cleaned_chunk)
                p_label = f" (Page {page_m.group(1)})" if page_m else ""
                context_parts.append(f"[Document: {doc.original_name}{p_label}]\n{cleaned_chunk}")
                source = {
                    'name': doc.original_name,
                    'source': doc.original_name,
                    'doc_id': doc.id,
                    'url': f'/ai/document/{doc.id}',
                    'score': round(score, 3),
                }
                if not any(s.get('doc_id') == doc.id for s in sources):
                    sources.append(source)
            else:
                context_parts.append(cleaned_chunk)

    if not context_parts:
        if doc_ids:
            ordered = sorted(chunks, key=lambda c: (c.document_id, c.chunk_index))[:min(top_k, 4)]
            fallback_parts = []
            fallback_sources = []
            for c in ordered:
                doc = docs_map.get(c.document_id)
                if not doc:
                    continue
                cleaned_chunk = clean_extracted_text(c.content)
                page_m = re.search(r'\[Page\s+(\d+)\]', cleaned_chunk)
                p_label = f" (Page {page_m.group(1)})" if page_m else ""
                fallback_parts.append(f"[Document: {doc.original_name}{p_label}]\n{cleaned_chunk}")
                if not any(s.get('doc_id') == doc.id for s in fallback_sources):
                    fallback_sources.append({
                        'name': doc.original_name,
                        'source': doc.original_name,
                        'doc_id': doc.id,
                        'url': f'/ai/document/{doc.id}',
                        'score': 0.5,
                    })
            if fallback_parts:
                return '\n\n'.join(fallback_parts), fallback_sources, 'partial'
        return '', [], 'none'

    # Verify full term coverage across all returned chunks (detect partial answers when e.g. 'pooling' is missing)
    combined_lower = '\n'.join(context_parts).lower()
    if effective_words:
        overall_cov = sum(1 for _, pat in word_patterns if pat.search(combined_lower)) / len(effective_words)
    else:
        overall_cov = max_cov
    # Prevent weak/unrelated KB documents from being attached when querying the college knowledge base
    if not doc_ids and (max_score < 0.36 or (effective_words and overall_cov < 0.45 and max_score < 0.45)):
        return '', [], 'none'
    relevance = 'high' if (max_score >= 0.42 and overall_cov >= 0.85) else 'partial'
    return '\n\n'.join(context_parts), sources, relevance


def retrieve_context(query, top_k=6, exclude_syllabus=False, doc_ids=None, target_page=None):
    """Backward-compatible wrapper returning (context_text, sources)."""
    ctx, srcs, _ = retrieve_context_with_meta(
        query, top_k=top_k, exclude_syllabus=exclude_syllabus, doc_ids=doc_ids, target_page=target_page
    )
    return ctx, srcs


def keyword_search(query, exclude_syllabus=False, extra_terms=None, doc_ids=None, target_page=None):
    """
    Strict lexical retrieval fallback based on word-boundary token overlap.
    """
    intent = extract_subject_intent(query)
    raw_words = [re.sub(r'[^a-z0-9]', '', w) for w in (query or '').lower().split()]
    words = [w for w in raw_words if len(w) > 1 and w not in RAG_STOPWORDS and not (w in intent['matched_codes'] and extra_terms)]
    if extra_terms:
        for t in extra_terms[:6]:
            if t not in words:
                words.append(t.lower())
    if not words:
        return '', []
    pats = [re.compile(rf'\b{re.escape(w)}\b') for w in words]
    chunk_q = DocumentChunk.query
    if doc_ids:
        chunk_q = chunk_q.filter(DocumentChunk.document_id.in_(list(doc_ids)))
        docs_map = {d.id: d for d in Document.query.filter(Document.id.in_(list(doc_ids))).all()}
    else:
        docs_map = {d.id: d for d in Document.query.filter(Document.student_id.is_(None)).all()}
    chunks = chunk_q.all()
    results = []
    doc_hits = {}

    min_matches = max(1, (len(words) + 1) // 2) if len(words) >= 2 else 1

    for chunk in chunks:
        doc = docs_map.get(chunk.document_id)
        if not doc:
            continue
        if exclude_syllabus and 'syllabus' in doc.original_name.lower():
            continue
        if not doc_ids and not _doc_matches_sem(doc, intent.get('sem_num')):
            continue
        content_lower = chunk.content.lower()
        title_lower = doc.original_name.lower()
        matches = sum(1 for pat in pats if pat.search(content_lower) or pat.search(title_lower))
        if target_page is not None and re.search(rf'\[Page\s+{target_page}\b', chunk.content, re.IGNORECASE):
            matches += 2
        if matches >= min_matches:
            results.append((matches, clean_extracted_text(chunk.content)))
            if doc.id not in doc_hits or doc_hits[doc.id][0] < matches:
                doc_hits[doc.id] = (matches, doc.original_name)

    results.sort(key=lambda x: x[0], reverse=True)
    context = '\n\n'.join([r[1] for r in results[:4]])
    sources = [
        {
            'name': name,
            'source': name,
            'doc_id': doc_id,
            'url': f'/ai/document/{doc_id}',
            'score': round(hits / max(len(words), 1), 2)
        }
        for doc_id, (hits, name) in sorted(doc_hits.items(), key=lambda x: -x[1][0])
    ]
    return context, sources
