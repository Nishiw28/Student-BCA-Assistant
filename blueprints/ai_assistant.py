from flask import Blueprint, render_template, request, jsonify, session, send_from_directory, send_file, current_app, abort
from extensions import db
from models import StudentUser, ChatConversation, ChatHistory, ChatFeedback, Document
from datetime import datetime
import uuid
import os
import re
import json

ai_bp = Blueprint('ai', __name__)

def _get_current_student():
    """Returns the currently signed-in StudentUser from Flask session, restoring across ephemeral DB resets."""
    sid = session.get('student_id')
    s_email = session.get('student_email')
    if not sid and not s_email:
        return None
    student = db.session.get(StudentUser, sid) if sid else None
    if not student and s_email:
        student = StudentUser.query.filter_by(email=s_email).first()
    if not student and s_email and session.get('student_pw_hash'):
        student = StudentUser(
            email=s_email,
            name=session.get('student_name') or s_email.split('@')[0].title(),
            password_hash=session.get('student_pw_hash'),
        )
        db.session.add(student)
        db.session.commit()
    if not student:
        session.pop('student_id', None)
        session.pop('student_email', None)
        session.pop('student_name', None)
        session.pop('student_pw_hash', None)
        return None
    session.permanent = True
    session['student_id'] = student.id
    if not session.get('student_pw_hash'):
        session['student_pw_hash'] = student.password_hash
    return student

def render_chat_desk():
    """Renders the ChatGPT/Claude-style BCA AI Workspace (Sign-In required before viewing or starting chats)."""
    if 'chat_session_id' not in session:
        session['chat_session_id'] = str(uuid.uuid4())

    student = _get_current_student()
    conversations = []
    active_conv_id = None
    history_rows = []

    if student:
        conversations = ChatConversation.query.filter_by(student_id=student.id).order_by(ChatConversation.updated_at.desc()).all()
        req_chat_id = request.args.get('chat', type=int)
        if request.args.get('new') == '1':
            session.pop('conversation_id', None)
            active_conv_id = None
        elif req_chat_id:
            conv = ChatConversation.query.filter_by(id=req_chat_id, student_id=student.id).first()
            if conv:
                active_conv_id = conv.id
                session['conversation_id'] = conv.id
        elif session.get('conversation_id'):
            conv = ChatConversation.query.filter_by(id=session['conversation_id'], student_id=student.id).first()
            if conv:
                active_conv_id = conv.id
            else:
                session.pop('conversation_id', None)

        if active_conv_id:
            history_rows = ChatHistory.query.filter_by(
                conversation_id=active_conv_id, student_id=student.id
            ).order_by(ChatHistory.created_at).all()
    else:
        # Strict privacy: never load or expose any chat history before student sign-in
        session.pop('conversation_id', None)

    history = []
    for h in history_rows:
        parsed_sources = []
        if h.sources_json:
            try:
                parsed_sources = json.loads(h.sources_json)
            except Exception:
                parsed_sources = []
        history.append({
            'id': h.id,
            'role': h.role,
            'content': h.content,
            'sources': parsed_sources
        })

    indexed_docs = Document.query.filter(
        Document.status == 'processed',
        Document.student_id.is_(None)
    ).order_by(Document.uploaded_at.desc()).all()

    attached_docs = []
    if student and active_conv_id:
        attached_docs = Document.query.filter_by(
            student_id=student.id,
            conversation_id=active_conv_id,
            status='processed'
        ).order_by(Document.uploaded_at.asc()).all()

    return render_template(
        'ai_assistant.html',
        history=history,
        indexed_docs=indexed_docs,
        attached_docs=attached_docs,
        student_user=student,
        conversations=conversations,
        active_conv_id=active_conv_id
    )

@ai_bp.route('/')
def index():
    return render_chat_desk()

def _dedupe_chunks_text(chunks):
    """Joins DocumentChunk rows while preserving line breaks and removing repeated overlap boundaries."""
    from ai.rag import clean_extracted_text
    merged = []
    for ch in chunks:
        part = re.sub(r'[ \t]+', ' ', clean_extracted_text(ch.content or "")).strip()
        if not part:
            continue
        if merged:
            prev = merged[-1]
            max_ov = min(len(prev), len(part), 800)
            ov_len = 0
            for k in range(max_ov, 18, -1):
                if prev.endswith(part[:k]):
                    ov_len = k
                    break
            part = part[ov_len:].lstrip()
        if part:
            merged.append(part)
    return "\n\n".join(merged)


def _format_raw_doc_markdown(text_body):
    """Structures squished assignment/code or theory chunks into headings, bullets, numbered lists, and code blocks."""
    txt = text_body or ""
    # 1. Structure programming assignments if 'Program to ...' style blocks exist
    hdr_pat = (
        r'(?<!\n)\s*('
        r'Program\s+to\s+[^.:\n]{4,90}[.:]'
        r'|Gradio\s+(?:and|with|example)[^:\n]{0,50}:'
        r'|Hugging\s*face\s+example\s*:'
        r'|TextBlob(?=\s+import\b)'
        r')'
    )
    if re.search(hdr_pat, txt, flags=re.IGNORECASE):
        txt = re.sub(hdr_pat, r'\n\n## \1\n\n```python\n', txt, flags=re.IGNORECASE)
        parts = re.split(r'(\n\n## [^\n]+\n\n```python\n)', txt)
        if len(parts) > 1:
            rebuilt = [parts[0]]
            for i in range(1, len(parts), 2):
                hdr = parts[i]
                body = parts[i + 1] if i + 1 < len(parts) else ""
                body = re.sub(r'\s*(#[^\n]{3,65}?)\s+(?=[a-zA-Z_%])', r'\n\1\n', body)
                body = re.sub(
                    r'\s+(%pip\s+|import\s+|from\s+[a-zA-Z0-9_.]+\s+import\s+|def\s+[a-zA-Z0-9_]+\s*\(|'
                    r'class\s+[A-Z]|return\s+|print\s*\(|with\s+open\s*\(|for\s+[a-zA-Z_][a-zA-Z0-9_,\s]*\s+in\s+|'
                    r'if\s*\(?[a-zA-Z_]|elif\s*\(?[a-zA-Z_]|else\s*:|'
                    r'plt\.|st\.|gr\.|model\.|df\[|df\.|train_images\s*=|test_images\s*=|'
                    r'loss\s*=|vectorizer\s*=|data\s*=|X\s*=|y\s*=|sia\s*=|iface\s*=|demo\s*=|classifier\s*=)',
                    r'\n\1',
                    body,
                )
                rebuilt.append(hdr + body.strip() + "\n```\n")
            txt = "\n".join(rebuilt)
        txt = re.sub(r'```\s*```python', '', txt)
        return txt.strip()

    # 2. Structure squished theory/notes text into readable headings, numbered lists, and bullets
    txt = re.sub(r'\s+(\d{1,2}\.\s+[A-Z])', r'\n\1', txt)
    txt = re.sub(r'(?<=[.!?])\s+([A-Z][A-Za-z0-9\s\-/()]{2,45}\s*:\s+[A-Z])', r'\n- **\1', txt)
    txt = re.sub(r'\n-\s+\*\*([^*:\n]{2,45})\s*:\s*', r'\n- **\1:** ', txt)
    # Break long paragraphs into crisp bullet/paragraph chunks every 3 sentences
    out_lines = []
    for line in txt.splitlines():
        ls = line.strip()
        if not ls:
            continue
        if len(ls) > 420 and not re.match(r'^(?:#|\d+\.|-|\*)', ls):
            sents = re.split(r'(?<=[.!?])\s+(?=[A-Z])', ls)
            for idx_s in range(0, len(sents), 3):
                out_lines.append(" ".join(sents[idx_s:idx_s + 3]))
                out_lines.append("")
        else:
            out_lines.append(ls)
    return "\n".join(out_lines).strip()


@ai_bp.route('/document/<int:doc_id>')
def view_document(doc_id):
    doc = Document.query.get_or_404(doc_id)
    if doc.student_id is not None:
        student = _get_current_student()
        if not student or student.id != doc.student_id:
            return abort(403, description="Access denied.")
    upload_folder = current_app.config.get('UPLOAD_FOLDER')
    kb_folder = current_app.config.get('KNOWLEDGE_BASE_FOLDER')

    disk_folder = None
    if upload_folder and os.path.exists(os.path.join(upload_folder, doc.filename)):
        disk_folder = upload_folder
    elif kb_folder and os.path.exists(os.path.join(kb_folder, doc.filename)):
        disk_folder = kb_folder

    from models import DocumentChunk
    chunks = DocumentChunk.query.filter_by(document_id=doc.id).order_by(DocumentChunk.chunk_index.asc()).all()

    # 1. Clean PDF export on demand (?download=pdf)
    if request.args.get('download') == 'pdf':
        if not chunks and disk_folder and (doc.file_type or '').lower() == 'pdf':
            return send_from_directory(disk_folder, doc.filename, as_attachment=True, download_name=doc.original_name)
        raw_deduped = _dedupe_chunks_text(chunks) if chunks else "No extracted text available for this document."
        text_body = _format_raw_doc_markdown(raw_deduped)
        # If this is a prose/theory document (not raw code) without clear headings/diagrams yet, structure via AI
        if chunks and "```python" not in text_body and len(raw_deduped) <= 7500:
            try:
                from ai.grok_client import get_grok_response
                fmt_prompt = (
                    "Reformat ONLY the provided study document text into clean, exam-ready Markdown notes with:\n"
                    "- Clear '##' and '###' headings\n"
                    "- Concise bullet points ('-') and numbered steps ('1.', '2.')\n"
                    "- Bold key terms\n"
                    "- A simple ```mermaid flowchart TD diagram if the topic describes a process/algorithm\n"
                    "Preserve all facts accurately without inventing external content."
                )
                ai_md, ai_err = get_grok_response(fmt_prompt, raw_deduped, [], route="general_ai")
                if ai_md and not ai_err and len(ai_md) > 120:
                    text_body = ai_md
            except Exception:
                pass
        from ai.pdf_exporter import generate_notes_pdf
        pdf_buf, pdf_name = generate_notes_pdf(text_body, title=doc.original_name)
        return send_file(pdf_buf, mimetype='application/pdf', as_attachment=True, download_name=pdf_name)

    # 2. Raw original file download (?raw=1) or native inline PDF viewer when PDF exists on disk
    if disk_folder and (request.args.get('raw') == '1' or (doc.file_type or '').lower() == 'pdf'):
        return send_from_directory(
            disk_folder,
            doc.filename,
            as_attachment=(request.args.get('raw') == '1'),
            download_name=doc.original_name
        )

    # 3. Clean, formatted HTML Reader View (for DOCX/PPTX/TXT or seeded PDFs not on ephemeral cloud disk)
    from markupsafe import escape as html_escape
    if chunks:
        text_body = _format_raw_doc_markdown(_dedupe_chunks_text(chunks))
        meta_bits = []
        if doc.semester:
            meta_bits.append(f"Semester {doc.semester}")
        if doc.subject:
            meta_bits.append(doc.subject)
        if doc.unit:
            meta_bits.append(f"Unit {doc.unit}")
        meta_str = " | ".join(meta_bits) if meta_bits else "Knowledge Base Document"

        # Format [Page N] / [Slide N] markers, headings, and code blocks cleanly
        formatted_blocks = []
        for para in text_body.split("\n\n"):
            p_str = para.strip()
            if not p_str:
                continue
            page_m = re.match(r'^\[(Page\s+\d+(?:\s*-\s*Slide\s+\d+)?)\]\s*(.*)$', p_str, re.DOTALL)
            if page_m:
                formatted_blocks.append(f"<div class='page-badge'>{html_escape(page_m.group(1))}</div>")
                p_str = page_m.group(2).strip()
            if not p_str:
                continue
            if p_str.startswith("```"):
                code_inner = re.sub(r'^```[a-zA-Z0-9_-]*\s*', '', p_str)
                code_inner = re.sub(r'\s*```$', '', code_inner)
                formatted_blocks.append(
                    f"<pre style='background:#0f172a;color:#e2e8f0;padding:14px 16px;border-radius:10px;"
                    f"overflow-x:auto;font-size:.86rem;line-height:1.55;margin:8px 0 14px;'><code>{html_escape(code_inner)}</code></pre>"
                )
            elif p_str.startswith("## "):
                formatted_blocks.append(f"<h2>{html_escape(p_str[3:].strip())}</h2>")
            else:
                formatted_blocks.append(f"<p>{html_escape(p_str).replace(chr(10), '<br>')}</p>")

        raw_btn = (
            f"<a class='btn btn-outline' href='/ai/document/{doc.id}?raw=1'>Download Original ({html_escape((doc.file_type or '').upper())})</a>"
            if disk_folder else ""
        )
        html_doc = (
            "<!DOCTYPE html><html><head><meta charset='utf-8'>"
            f"<title>{html_escape(doc.original_name)}</title>"
            "<style>body{font-family:system-ui,-apple-system,sans-serif;max-width:900px;margin:28px auto;padding:0 18px;color:#1e293b;line-height:1.7;background:#f8fafc;}"
            ".card{background:#fff;border:1px solid #e2e8f0;border-radius:14px;padding:28px;box-shadow:0 4px 18px rgba(15,23,42,.05);}"
            ".topbar{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:12px;margin-bottom:18px;padding-bottom:14px;border-bottom:1px solid #e2e8f0;}"
            "h1{color:#0f172a;font-size:1.25rem;margin:0 0 4px;} .meta{color:#64748b;font-size:.88rem;}"
            ".actions{display:flex;flex-wrap:wrap;gap:8px;}"
            ".btn{display:inline-block;padding:8px 14px;border-radius:8px;font-size:.85rem;font-weight:600;text-decoration:none;}"
            ".btn-primary{background:#1e40af;color:#fff;} .btn-outline{background:#f1f5f9;color:#1e293b;border:1px solid #cbd5e1;}"
            ".page-badge{display:inline-block;background:#e0e7ff;color:#1e3a8a;font-size:.78rem;font-weight:700;padding:3px 10px;border-radius:999px;margin:14px 0 6px;}"
            "h2{color:#0f766e;font-size:1.05rem;margin:16px 0 6px;} p{margin:0 0 10px;font-size:.96rem;}</style></head><body><div class='card'>"
            "<div class='topbar'><div>"
            f"<h1>{html_escape(doc.original_name)}</h1><div class='meta'>{html_escape(meta_str)}</div>"
            "</div><div class='actions'>"
            f"<a class='btn btn-primary' href='/ai/document/{doc.id}?download=pdf'>Download Clean PDF</a>"
            f"{raw_btn}"
            "<a class='btn btn-outline' href='/'>Back to Chat</a>"
            "</div></div>"
            f"{''.join(formatted_blocks)}</div></body></html>"
        )
        return html_doc, 200, {'Content-Type': 'text/html; charset=utf-8'}

    return abort(404, description="Document file not found on server.")


@ai_bp.route('/upload', methods=['POST'])
def student_upload_document():
    """Allows signed-in students to attach PDF/DOCX/TXT documents directly in chat for Document-First RAG."""
    student = _get_current_student()
    if not student:
        return jsonify({'error': 'Please sign in first to upload documents.', 'auth_required': True}), 401

    if 'file' not in request.files:
        return jsonify({'error': 'No file provided.'}), 400
    file = request.files['file']
    if not file or not file.filename:
        return jsonify({'error': 'No file selected.'}), 400

    ext = file.filename.rsplit('.', 1)[1].lower() if '.' in file.filename else ''
    if ext == 'doc':
        return jsonify({'error': 'Legacy .doc format is not supported directly. Please save as .docx or .pdf and attach again.'}), 400
    if ext == 'ppt':
        return jsonify({'error': 'Legacy .ppt format is not supported directly. Please save as .pptx or .pdf and attach again.'}), 400
    if ext not in {'pdf', 'docx', 'pptx', 'txt', 'md', 'csv'}:
        return jsonify({'error': 'Supported formats for chat attachments are PDF, DOCX, PPTX, TXT, MD, and CSV.'}), 400

    from werkzeug.utils import secure_filename
    from ai.rag import process_document

    safe_orig = secure_filename(file.filename) or f"attachment_{int(datetime.utcnow().timestamp())}.{ext}"
    unique_name = f"stu_{student.id}_{uuid.uuid4()}_{safe_orig}"
    upload_folder = current_app.config['UPLOAD_FOLDER']
    os.makedirs(upload_folder, exist_ok=True)
    filepath = os.path.join(upload_folder, unique_name)
    file.save(filepath)

    if 'chat_session_id' not in session:
        session['chat_session_id'] = str(uuid.uuid4())

    req_conv_id = request.form.get('conversation_id', type=int) or session.get('conversation_id')
    conv = ChatConversation.query.filter_by(id=req_conv_id, student_id=student.id).first() if req_conv_id else None
    if not conv:
        conv = ChatConversation(
            student_id=student.id,
            session_id=session['chat_session_id'],
            title=f"Document: {safe_orig[:40]}"
        )
        db.session.add(conv)
        db.session.commit()
        session['conversation_id'] = conv.id

    doc = Document(
        filename=unique_name,
        original_name=safe_orig,
        file_type=ext,
        status='processing',
        student_id=student.id,
        conversation_id=conv.id,
        uploaded_at=datetime.utcnow(),
    )
    db.session.add(doc)
    db.session.commit()

    success, msg = process_document(doc.id, filepath, ext)
    if not success:
        return jsonify({'error': msg, 'doc_id': doc.id}), 400

    return jsonify({
        'success': True,
        'doc_id': doc.id,
        'name': doc.original_name,
        'file_type': doc.file_type,
        'chunk_count': doc.chunk_count,
        'conversation_id': conv.id,
        'conversation_title': conv.title,
        'url': f'/ai/document/{doc.id}',
        'message': f'Attached "{doc.original_name}" ({doc.chunk_count} sections indexed). Ask any question about it!',
    })


@ai_bp.route('/uploads/<int:doc_id>', methods=['DELETE'])
def student_remove_document(doc_id):
    """Detaches/deletes a student-uploaded chat document owned by the signed-in student."""
    student = _get_current_student()
    if not student:
        return jsonify({'error': 'Authentication required.', 'auth_required': True}), 401
    doc = Document.query.filter_by(id=doc_id, student_id=student.id).first()
    if not doc:
        return jsonify({'error': 'Document not found.'}), 404
    from models import DocumentChunk
    DocumentChunk.query.filter_by(document_id=doc.id).delete()
    fpath = os.path.join(current_app.config['UPLOAD_FOLDER'], doc.filename)
    if os.path.exists(fpath):
        try:
            os.remove(fpath)
        except Exception:
            pass
    db.session.delete(doc)
    db.session.commit()
    return jsonify({'success': True})

def _prepare_web_search_query(user_message):
    """Normalizes typos/CS acronyms and sharpens uploaded-doc/project/career queries for clean web results."""
    q = user_message.strip()
    ql = q.lower()
    if any(k in ql for k in ('project topic', 'project topics', 'project idea', 'project ideas', 'mini project', 'final year project')) and 'bca' in ql:
        return 'best BCA computer science AI final year project ideas topics 2026'
    q_norm = re.sub(r'\bwht\b', 'what', q, flags=re.IGNORECASE)
    q_norm = re.sub(r'\babt\b', 'about', q_norm, flags=re.IGNORECASE)
    # Remove document-reference filler when falling back to web search from an uploaded-doc query
    q_norm = re.sub(
        r'\b(?:from|in|of|using)\s+(?:my|the|this|attached|uploaded)?\s*(?:pdf|document|doc|file|notes|uploaded notes)\b',
        ' ',
        q_norm,
        flags=re.IGNORECASE,
    )
    q_norm = re.sub(r'^(?:explain|define|describe|tell me about)\s+', '', q_norm, flags=re.IGNORECASE)
    q_norm = re.sub(r'\band\s+(?:also\s+)?add\b', ' ', q_norm, flags=re.IGNORECASE)
    # Expand common CS/AI acronyms for accurate technical web search
    acronyms = [
        (r'\brag\b', 'RAG Retrieval Augmented Generation'),
        (r'\bllm\b', 'LLM Large Language Model'),
        (r'\bcnn\b', 'Convolutional Neural Network CNN'),
        (r'\bann\b', 'Artificial Neural Network ANN'),
        (r'\brnn\b', 'Recurrent Neural Network RNN'),
        (r'\bgan\b', 'Generative Adversarial Network GAN'),
        (r'\bnlp\b', 'Natural Language Processing NLP'),
        (r'\bdbms\b', 'DBMS Database Management System'),
        (r'\boops?\b', 'OOP Object Oriented Programming'),
    ]
    for pat, repl in acronyms:
        q_norm = re.sub(pat, repl, q_norm, flags=re.IGNORECASE)
    q_norm = re.sub(r'\s+', ' ', q_norm).strip(' ,.-?')
    return q_norm or q

def _is_open_ended_suggestion_query(user_message):
    """Detects open-ended recommendation, project idea, roadmap, or brainstorming queries."""
    ql = user_message.lower()
    triggers = (
        'suggest', 'suggestion', 'suggestions', 'idea', 'ideas',
        'project topic', 'project topics', 'mini project', 'final year project',
        'recommend', 'trending', 'roadmap', 'career option', 'career options',
        'interview question', 'brainstorm'
    )
    return any(t in ql for t in triggers)

def _is_unverified_college_query(user_message):
    """Checks if query specifically asks about unverified college-only logistics (fees, deadlines, admissions open)."""
    ql = user_message.lower()
    college_terms = ('ncsc', 'narmada college', 'bharuch', 'vnsgu', 'gcas', 'college office')
    restricted_topics = ('admission open', 'admissions open', 'apply now', 'last date', 'deadline', 'fee structure', 'fees', 'hostel fee', 'scholarship amount')
    return any(t in ql for t in restricted_topics) or (any(c in ql for c in college_terms) and any(k in ql for k in ('fee', 'date', 'deadline', 'open', 'warden', 'hostel')))

def _is_syllabus_outline_only(user_message, sources):
    """Returns True if local matches only come from syllabus topic outlines while user asks a conceptual question."""
    if not sources:
        return False
    ql = user_message.lower()
    syllabus_intent = any(w in ql for w in ('syllabus', 'sem ', 'sem-', 'semester', 'subject', 'subjects', 'credit', 'credits', 'ncsc', 'vnsgu', 'college', 'faculty', 'exam'))
    if syllabus_intent:
        return False
    return all('syllabus' in (s.get('name', '') or '').lower() for s in sources)

def _handle_casual_conversation(user_message):
    """Handles normal greetings, small talk, thanks, and identity questions naturally."""
    cleaned = re.sub(r'[^\w\s]', '', user_message.lower()).strip()
    cleaned = re.sub(r'\s+', ' ', cleaned)
    if not cleaned:
        return None

    greetings = {'hi', 'hii', 'hiii', 'hello', 'helo', 'hey', 'heyy', 'hola', 'namaste',
                 'good morning', 'good afternoon', 'good evening', 'gm', 'ge'}
    wellbeing = {'how are you', 'how r u', 'hru', 'kaise ho', 'kya haal', 'whats up', 'wassup', 'sup'}
    thanks = {'thanks', 'thank you', 'thank u', 'thx', 'ty', 'shukriya', 'dhanyawad', 'thankyou'}
    acks = {'ok', 'okay', 'oky', 'okk', 'fine', 'cool', 'nice', 'great', 'good', 'awesome', 'got it', 'understood'}
    farewells = {'bye', 'byee', 'goodbye', 'good bye', 'see you', 'cya', 'good night', 'gn'}
    identity = {'who are you', 'what is your name', 'what can you do', 'help', 'help me'}

    # Allow short prefix greetings like "hi there", "hello sir", "hey assistant"
    words = cleaned.split()
    is_short_greeting = len(words) <= 3 and words[0] in {'hi', 'hii', 'hiii', 'hello', 'hey', 'namaste'} and not any(
        k in cleaned for k in ('bca', 'sem', 'syllabus', 'rag', 'ai', 'ml', 'python', 'java', 'what', 'explain', 'define')
    )

    if cleaned in greetings or is_short_greeting:
        return (
            "Hello! 👋 I am the **Student BCA Assistant**.\n\n"
            "How can I help you today? You can ask me about:\n\n"
            "- **BCA Syllabus & Subjects** (Semesters 1 to 6 under VNSGU)\n"
            "- **Course Notes & Assignments** (AI, ML, Python, Java, DBMS, Web Development, Cyber Security)\n"
            "- **Academic Concepts & Exam Answers** (definitions, comparisons in tables, 5/10-mark answers)\n"
            "- **General Computer Science Topics** (powered by RAG + Web Search)"
        )
    if cleaned in wellbeing:
        return (
            "I'm doing great, thank you for asking! 😊\n\n"
            "I'm ready to help you with your BCA studies, syllabus questions, assignments, or technical concepts. What would you like to learn today?"
        )
    if cleaned in thanks:
        return "You're welcome! 😊 Feel free to ask anytime if you have more questions about your BCA subjects, syllabus, or assignments."
    if cleaned in acks:
        return "Great! Let me know whenever you'd like to ask your next question."
    if cleaned in farewells:
        return "Goodbye! 👋 Best of luck with your BCA studies at NCSC. Come back anytime you need help!"
    if cleaned in identity:
        return (
            "### About Me\n\n"
            "I am the **Student BCA Assistant**, built using **Retrieval-Augmented Generation (RAG)** for Narmada College of Science & Commerce, Bharuch.\n\n"
            "- **Document-Grounded Answers:** I search your uploaded semester syllabi, notes, and assignments first.\n"
            "- **Web Search Citations:** For broader technical or AI topics, I look up verified web references.\n"
            "- **Exam-Ready Format:** Ask for definitions, comparison tables, short notes, or 5/10-mark answers!"
        )
    return None

@ai_bp.route('/auth/register', methods=['POST'])
def student_register():
    """Registers a new student email account so their chat history persists strictly per account."""
    data = request.get_json() or {}
    email = (data.get('student_email') or data.get('email') or '').strip().lower()
    name = (data.get('name') or '').strip()
    password = data.get('student_password') or data.get('password') or ''

    if not re.match(r'^[^@\s]+@[^@\s]+\.[^@\s]+$', email):
        return jsonify({'error': 'Please enter a valid email address.'}), 400
    if len(password) < 4:
        return jsonify({'error': 'Password must be at least 4 characters.'}), 400
    if StudentUser.query.filter_by(email=email).first():
        return jsonify({'error': 'This email is already registered. Please sign in instead.'}), 400

    if not name:
        name = email.split('@')[0].replace('.', ' ').title()

    student = StudentUser(email=email, name=name)
    student.set_password(password)
    db.session.add(student)
    db.session.commit()

    session.pop('conversation_id', None)
    session.permanent = True
    session['student_id'] = student.id
    session['student_email'] = student.email
    session['student_name'] = student.name
    session['student_pw_hash'] = student.password_hash
    session['chat_session_id'] = str(uuid.uuid4())
    return jsonify({'success': True, 'email': student.email, 'name': student.name})

@ai_bp.route('/auth/login', methods=['POST'])
def student_login():
    """Authenticates a student via email & password and loads only their saved conversations."""
    data = request.get_json() or {}
    email = (data.get('student_email') or data.get('email') or '').strip().lower()
    password = data.get('student_password') or data.get('password') or ''

    student = StudentUser.query.filter_by(email=email).first()
    if not student or not student.check_password(password):
        return jsonify({'error': 'Invalid email or password.'}), 401

    session.pop('conversation_id', None)
    session.permanent = True
    session['student_id'] = student.id
    session['student_email'] = student.email
    session['student_name'] = student.name
    session['student_pw_hash'] = student.password_hash
    session['chat_session_id'] = str(uuid.uuid4())
    return jsonify({'success': True, 'email': student.email, 'name': student.name})

@ai_bp.route('/auth/logout', methods=['POST'])
def student_logout():
    """Logs out the student and clears session pointers so previous chats are hidden."""
    session.pop('student_id', None)
    session.pop('student_email', None)
    session.pop('student_name', None)
    session.pop('student_pw_hash', None)
    session.pop('conversation_id', None)
    session['chat_session_id'] = str(uuid.uuid4())
    return jsonify({'success': True})


@ai_bp.route('/conversations/export', methods=['GET'])
def export_student_conversations():
    """Exports all saved conversations and messages for the signed-in student (client-side backup)."""
    student = _get_current_student()
    if not student:
        return jsonify({'error': 'Authentication required.'}), 401
    convs = ChatConversation.query.filter_by(student_id=student.id).order_by(ChatConversation.updated_at.asc()).all()
    payload = []
    for c in convs:
        msgs = ChatHistory.query.filter_by(conversation_id=c.id, student_id=student.id).order_by(ChatHistory.created_at.asc()).all()
        if not msgs:
            continue
        payload.append({
            'title': c.title,
            'messages': [
                {
                    'role': m.role,
                    'content': m.content,
                    'sources_json': m.sources_json or '[]',
                }
                for m in msgs
            ],
        })
    return jsonify({'conversations': payload})


@ai_bp.route('/conversations/restore', methods=['POST'])
def restore_student_conversations():
    """Restores student conversations from client backup only if the server DB currently has none."""
    student = _get_current_student()
    if not student:
        return jsonify({'error': 'Authentication required.'}), 401
    if ChatConversation.query.filter_by(student_id=student.id).count() > 0:
        return jsonify({'restored': 0})

    data = request.get_json() or {}
    convs = data.get('conversations') or []
    if 'chat_session_id' not in session:
        session['chat_session_id'] = str(uuid.uuid4())
    restored = 0
    for c_data in convs[:25]:
        msgs = c_data.get('messages') or []
        if not msgs:
            continue
        conv = ChatConversation(
            student_id=student.id,
            session_id=session['chat_session_id'],
            title=(c_data.get('title') or 'Saved Chat')[:120],
        )
        db.session.add(conv)
        db.session.flush()
        for m in msgs[:80]:
            db.session.add(ChatHistory(
                session_id=session['chat_session_id'],
                student_id=student.id,
                conversation_id=conv.id,
                role=m.get('role') if m.get('role') in ('user', 'assistant') else 'user',
                content=m.get('content') or '',
                sources_json=m.get('sources_json') or '[]',
                created_at=datetime.utcnow(),
            ))
        restored += 1
        session['conversation_id'] = conv.id
    db.session.commit()
    return jsonify({'restored': restored})


@ai_bp.route('/connectors', methods=['GET', 'POST'])
def manage_connectors():
    """Gets or updates active workspace connectors (GitHub, ArXiv, Web URL, Canva Mode) in session."""
    student = _get_current_student()
    if not student:
        return jsonify({'error': 'Authentication required.'}), 401
    if request.method == 'GET':
        return jsonify({'connectors': session.get('connectors', {})})
    data = request.get_json() or {}
    cfg = {
        'github_enabled': bool(data.get('github_enabled')),
        'github_repo': (data.get('github_repo') or '').strip()[:160],
        'arxiv_enabled': bool(data.get('arxiv_enabled')),
        'url_enabled': bool(data.get('url_enabled')),
        'url_target': (data.get('url_target') or '').strip()[:300],
        'canva_mode': bool(data.get('canva_mode')),
    }
    session['connectors'] = cfg
    return jsonify({'success': True, 'connectors': cfg})

@ai_bp.route('/conversations/new', methods=['POST'])
def new_conversation():
    """Starts a fresh conversation thread while keeping previous chats saved in sidebar."""
    student = _get_current_student()
    if not student:
        return jsonify({'error': 'Please sign in with your email first.', 'auth_required': True}), 401
    session.pop('conversation_id', None)
    return jsonify({'success': True})

@ai_bp.route('/conversations/<int:conv_id>', methods=['DELETE'])
def delete_conversation(conv_id):
    """Deletes a specific saved conversation belonging strictly to the signed-in student."""
    student = _get_current_student()
    if not student:
        return jsonify({'error': 'Authentication required.', 'auth_required': True}), 401
    conv = ChatConversation.query.filter_by(id=conv_id, student_id=student.id).first()
    if not conv:
        return jsonify({'error': 'Conversation not found.'}), 404
    ChatHistory.query.filter_by(conversation_id=conv.id, student_id=student.id).delete()
    db.session.delete(conv)
    db.session.commit()
    if session.get('conversation_id') == conv_id:
        session.pop('conversation_id', None)
    return jsonify({'success': True})

@ai_bp.route('/chat', methods=['POST'])
def chat():
    try:
        student = _get_current_student()
        if not student:
            return jsonify({'error': 'Please sign in with your email to chat.', 'auth_required': True}), 401

        from ai.grok_client import get_grok_response, rewrite_followup_query
        from ai.rag import retrieve_context_with_meta, extract_subject_intent, extract_syllabus_topics_for_subject
        from ai.query_router import route_query
        from ai.college_info import retrieve_college_portal_facts
        from ai.web_search import search_web_knowledge, search_wikipedia
        from ai.smart_formatter import format_structured_rag_response, _extract_comparison_targets

        if 'chat_session_id' not in session:
            session['chat_session_id'] = str(uuid.uuid4())

        data = request.get_json() or {}
        user_message = data.get('message', '').strip()

        if not user_message:
            return jsonify({'error': 'Empty message'}), 400

        req_conv_id = data.get('conversation_id') or session.get('conversation_id')
        conv = ChatConversation.query.filter_by(id=req_conv_id, student_id=student.id).first() if req_conv_id else None
        if not conv:
            conv_title = (user_message[:52] + '...') if len(user_message) > 52 else user_message
            conv = ChatConversation(student_id=student.id, session_id=session['chat_session_id'], title=conv_title)
            db.session.add(conv)
            db.session.commit()
            session['conversation_id'] = conv.id
        else:
            conv.updated_at = datetime.utcnow()
            conv_title = conv.title
        conv_id = conv.id

        # Save user message to history
        user_msg = ChatHistory(
            session_id=session['chat_session_id'],
            student_id=student.id,
            conversation_id=conv_id,
            role='user',
            content=user_message,
            created_at=datetime.utcnow()
        )
        db.session.add(user_msg)
        db.session.commit()

        # 1. Handle casual greetings / thanks / farewells immediately without RAG or LLM API
        casual_reply = _handle_casual_conversation(user_message)
        if casual_reply:
            assistant_msg = ChatHistory(
                session_id=session['chat_session_id'],
                student_id=student.id,
                conversation_id=conv_id,
                role='assistant',
                content=casual_reply,
                created_at=datetime.utcnow()
            )
            db.session.add(assistant_msg)
            db.session.commit()
            return jsonify({
                'response': casual_reply,
                'sources': [],
                'message_id': assistant_msg.id,
                'conversation_id': conv_id,
                'conversation_title': conv_title,
                'wants_pdf': False,
            })

        # Load recent conversation history for context & follow-up resolution
        recent_rows = ChatHistory.query.filter(
            ChatHistory.conversation_id == conv_id,
            ChatHistory.student_id == student.id,
            ChatHistory.id != user_msg.id
        ).order_by(ChatHistory.created_at.desc(), ChatHistory.id.desc()).limit(10).all()
        recent_rows.reverse()
        messages = [{'role': h.role, 'content': h.content} for h in recent_rows]

        # Collect active user-uploaded documents attached to this conversation (or explicitly passed)
        req_doc_ids = data.get('doc_ids') or []
        conv_docs = Document.query.filter_by(
            student_id=student.id,
            conversation_id=conv_id,
            status='processed'
        ).all()
        active_doc_ids = list({d.id for d in conv_docs} | {int(did) for did in req_doc_ids if str(did).isdigit()})

        # 2. Resolve follow-up pronouns ("this", "that", "it", "What about Maharashtra?")
        resolved_query, was_rewritten = rewrite_followup_query(
            user_message,
            messages,
            has_uploaded_docs=bool(active_doc_ids),
        )

        # 3. Intelligent Query Routing
        routing = route_query(resolved_query, conversation_history=messages, active_uploaded_doc_ids=active_doc_ids)
        route = routing['route']
        last_asst_msg = next((m.get('content', '') for m in reversed(messages) if m.get('role') == 'assistant'), '')
        if re.search(r'Semester\s+[1-6]\s+—\s+Available Subjects', last_asst_msg) and route in ('general_ai', 'clarify'):
            route = 'college_rag'
        format_info = routing['format_info']
        # Preserve transformation follow-up flags ("make it shorter", "in 2 lines") from original message
        from ai.query_router import detect_response_format
        orig_fmt = detect_response_format(user_message)
        if orig_fmt.get('is_transform_followup') or orig_fmt.get('is_two_lines'):
            format_info['target_length'] = orig_fmt['target_length']
            format_info['is_transform_followup'] = orig_fmt['is_transform_followup']
            format_info['is_two_lines'] = orig_fmt['is_two_lines']
        if orig_fmt.get('wants_pdf'):
            format_info['wants_pdf'] = True
        if orig_fmt.get('wants_pptx'):
            format_info['wants_pptx'] = True
        target_page = routing['target_page']
        intent = extract_subject_intent(resolved_query)
        notes_mode = (intent['is_notes_request'] or format_info.get('is_notes', False)) and not format_info.get('is_two_lines') and not format_info.get('is_transform_followup')

        # 3A. Clarification required (e.g., "Who is the CM?" with no state, or "Explain this PDF" with no file)
        if route == 'clarify':
            clarify_txt = routing['clarification_message']
            assistant_msg = ChatHistory(
                session_id=session['chat_session_id'],
                student_id=student.id,
                conversation_id=conv_id,
                role='assistant',
                content=clarify_txt,
                created_at=datetime.utcnow()
            )
            db.session.add(assistant_msg)
            db.session.commit()
            return jsonify({
                'response': clarify_txt,
                'sources': [],
                'message_id': assistant_msg.id,
                'conversation_id': conv_id,
                'conversation_title': conv_title,
                'wants_pdf': False,
            })

        doc_context = ""
        doc_sources = []
        doc_relevance = "none"
        web_context = ""
        web_citations = []
        portal_context = ""
        portal_sources = []
        syllabus_outline = ""
        syllabus_match = None

        # 3B. Route: User-Uploaded Documents (1st Priority, with Web Search Fallback if missing/partial)
        if route == 'uploaded_doc':
            doc_context, doc_sources, doc_relevance = retrieve_context_with_meta(
                resolved_query,
                top_k=10 if notes_mode else 7,
                doc_ids=active_doc_ids,
                target_page=target_page,
            )
            # If uploaded document only partially covers or does not contain the answer, supplement with Web Search
            # Skip web search for section-number queries (e.g. 3.4) or pure document overview queries (e.g. "isma kya hai")
            is_section_ref_only = bool(re.search(r"\b\d+\.\d+\b", resolved_query))
            is_doc_overview = bool(re.search(
                r"\b(?:what\s+is\s+(?:this|the)\s+(?:doc|document|pdf|file)|summarize|summary|overview|explain\s+this|kya\s+hai|isma|issme|ish\s+doc|kiska\s+form|kiske\s+bare)\b",
                resolved_query.lower(),
            ))
            needs_web_fill = (
                (doc_relevance == 'none')
                or (doc_relevance == 'partial' and not is_doc_overview and not is_section_ref_only)
                or any(k in resolved_query.lower() for k in ('including ', 'and also ', 'missing', 'additional'))
            ) and not (doc_relevance == 'none' and is_section_ref_only)
            if needs_web_fill and target_page is None:
                try:
                    m_inc = re.search(r"\b(?:including|and also|missing)\s+(.+)$", resolved_query, flags=re.IGNORECASE)
                    if doc_context and m_inc:
                        missing_part = m_inc.group(1).strip()
                        base_part = re.sub(
                            r"\b(?:explain|define|describe|from|my|the|uploaded|attached|notes|pdf|document|file)\b",
                            "",
                            resolved_query[:m_inc.start()],
                            flags=re.IGNORECASE,
                        ).strip(" ,.-")
                        ws_q = f"{base_part} {missing_part}".strip() if base_part else missing_part
                    else:
                        ws_q = _prepare_web_search_query(resolved_query)
                    web_context, web_citations = search_web_knowledge(
                        ws_q,
                        max_results=4,
                        deep_fetch=True,
                    )
                    if doc_context and web_context:
                        doc_relevance = 'partial'
                except Exception as e:
                    print("Uploaded-doc web fallback warning:", e)

        # 3C. Route: NCSC College Knowledge Base (Portal Facts + Syllabus-First Topic Routing + College RAG)
        elif route in ('college_rag', 'hybrid_college_web'):
            last_asst = next((m.get('content', '') for m in reversed(messages) if m.get('role') == 'assistant'), '')
            m_prev_sem = re.search(r'Semester\s+([1-6])\s+—\s+Available Subjects', last_asst)
            ql_clean = resolved_query.lower().strip()
            wants_all_sem = bool(m_prev_sem and re.search(r'\b(?:all|sab|sabhi|all subjects|everything|all of them)\b', ql_clean))
            if m_prev_sem and not wants_all_sem and not intent.get('sem_num'):
                resolved_query = f"Semester {m_prev_sem.group(1)} {resolved_query}"
                intent = extract_subject_intent(resolved_query)

            portal_context, portal_sources = retrieve_college_portal_facts(resolved_query)

            if wants_all_sem:
                from ai.syllabus_rag import retrieve_all_semester_notes
                sem_num = m_prev_sem.group(1)
                doc_context, doc_sources, doc_relevance = retrieve_all_semester_notes(sem_num, resolved_query, top_k=10)
                route = 'college_rag'
                notes_mode = True
            elif (
                intent.get('sem_num')
                and not intent.get('matched_codes')
                and not intent.get('requested_unit')
                and not portal_sources
            ):
                sem_num = intent['sem_num']
                sem_generic_words = {
                    'what', 'which', 'are', 'is', 'the', 'in', 'of', 'for', 'and', 'or', 'to', 'tell', 'about',
                    'sem', 'semester', 'ki', 'ka', 'ke', 'ko', 'kya', 'hai', 'hain', 'konsa', 'konse', 'kaun',
                    'notes', 'note', 'project', 'projects', 'practical', 'practicals', 'assignment', 'assignments',
                    'subject', 'subjects', 'course', 'courses', 'syllabus', 'pdf', 'doh', 'do', 'de', 'dedo',
                    'chahiye', 'give', 'me', 'all', 'list', 'show', 'provide', 'bca', 'study', 'material',
                    'materials', '1st', '2nd', '3rd', '4th', '5th', '6th', '1', '2', '3', '4', '5', '6',
                    'please', 'pls', 'can', 'you', 'get', 'find', 'batao', 'bata',
                    'hindi', 'english', 'gujarati', 'me', 'mein', 'explain', 'detail', 'detailed',
                    'short', 'brief', 'summary', 'banao', 'banakar', 'likho', 'sath', 'saath', 'with',
                }
                q_tokens = [w for w in re.findall(r'[a-z0-9]+', ql_clean) if w not in sem_generic_words]
                if not q_tokens:
                    from ai.syllabus_rag import get_semester_overview
                    all_sems = sorted({
                        (m[0] or m[1])
                        for m in re.findall(r'\bsem(?:ester)?\s*[-:.]?\s*0?([1-6])\b|\b([1-6])(?:st|nd|rd|th)?\s*sem(?:ester)?\b', ql_clean)
                    }) or [sem_num]
                    lines = []
                    dir_sources = []
                    first_subj_example = "the subject"
                    for s_num in all_sems:
                        ov = get_semester_overview(s_num)
                        if not ov['subjects']:
                            continue
                        if first_subj_example == "the subject":
                            first_subj_example = ov['subjects'][0]['subject']
                        lines.append(f"### Semester {s_num} — Available Subjects & Materials\n")
                        lines.append(f"We have **{ov['total_docs']} verified documents** across **{len(ov['subjects'])} subject area(s)** for **BCA Semester {s_num}**:\n")
                        for idx_s, subj in enumerate(ov['subjects'], start=1):
                            cc_lbl = f" (`{subj['course_code']}`)" if subj['course_code'] else ""
                            doc_cnt = len(subj['docs'])
                            unit_cnt = len(subj['units'])
                            lines.append(f"{idx_s}. **{subj['subject']}**{cc_lbl} — {unit_cnt} syllabus unit(s), {doc_cnt} document(s)")
                            for sd in subj['docs'][:2]:
                                lines.append(f"   - [{sd['name']}]({sd['url']})")
                                dir_sources.append({
                                    'name': sd['name'],
                                    'source': sd['name'],
                                    'doc_id': sd['id'],
                                    'url': sd['url'],
                                    'score': 0.9,
                                })
                        lines.append("")
                    if lines:
                        sem_label = f"Semester {', '.join(all_sems)}" if len(all_sems) > 1 else f"Semester {all_sems[0]}"
                        lines.append(
                            f"---\n**Would you like notes/materials for all subjects or a specific one?**\n"
                            f"- Reply with a **subject name or code** (for example, `{first_subj_example}`), OR\n"
                            f"- Reply **`all`** to get a combined overview of **all {sem_label} subjects**."
                        )
                        chooser_msg = "\n".join(lines)
                        assistant_msg = ChatHistory(
                            session_id=session['chat_session_id'],
                            student_id=student.id,
                            conversation_id=conv_id,
                            role='assistant',
                            content=chooser_msg,
                            sources_json=json.dumps(dir_sources),
                            created_at=datetime.utcnow()
                        )
                        db.session.add(assistant_msg)
                        db.session.commit()
                        return jsonify({
                            'response': chooser_msg,
                            'sources': dir_sources,
                            'message_id': assistant_msg.id,
                            'conversation_id': conv_id,
                            'conversation_title': conv_title,
                            'wants_pdf': False,
                            'wants_pptx': False,
                        })

            # If user is asking about a curriculum topic rather than portal logistics or syllabus list, try syllabus-first matching
            if not wants_all_sem and not portal_sources and not intent.get('is_syllabus_request'):
                try:
                    from ai.syllabus_rag import match_syllabus_topic, retrieve_subject_notes
                    syllabus_match = match_syllabus_topic(resolved_query)
                    if syllabus_match:
                        route = 'syllabus_rag'
                        doc_context, doc_sources, doc_relevance = retrieve_subject_notes(
                            resolved_query, syllabus_match, top_k=8 if format_info.get('is_detailed') else 6
                        )
                        if not doc_context:
                            clean_ut = re.sub(r"\bl\.\s*I\b.*$", "", syllabus_match.get("unit_title", "")).strip()
                            syl_q = f"{syllabus_match['subject']} {clean_ut}".strip()
                            web_context, web_citations = search_web_knowledge(
                                syl_q or _prepare_web_search_query(resolved_query), max_results=4, deep_fetch=True
                            )
                except Exception as sym_err:
                    print("Syllabus matching fallback warning:", sym_err)

            if not wants_all_sem and route != 'syllabus_rag':
                if notes_mode:
                    doc_context, doc_sources, doc_relevance = retrieve_context_with_meta(
                        resolved_query, top_k=10, exclude_syllabus=True
                    )
                    if not doc_context:
                        syllabus_outline = extract_syllabus_topics_for_subject(resolved_query, intent=intent)
                else:
                    doc_context, doc_sources, doc_relevance = retrieve_context_with_meta(
                        resolved_query, top_k=8 if format_info.get('is_detailed') else 6
                    )

                only_syllabus = _is_syllabus_outline_only(resolved_query, doc_sources)
                if (route == 'hybrid_college_web' or (notes_mode and not doc_context) or only_syllabus) and not _is_unverified_college_query(resolved_query):
                    try:
                        sq = (
                            f"{' '.join(intent['resolved_subjects'])} computer science study notes"
                            if (notes_mode and intent.get('resolved_subjects'))
                            else _prepare_web_search_query(resolved_query)
                        )
                        web_context, web_citations = search_web_knowledge(sq, max_results=4, deep_fetch=True)
                    except Exception as e:
                        print("College hybrid web fallback warning:", e)

        # 3D. Route: Live Web Search (Current affairs, PM/CM, weather, latest AI news, project ideas)
        elif route == 'web_search':
            try:
                web_context, web_citations = search_web_knowledge(
                    _prepare_web_search_query(resolved_query),
                    max_results=5,
                    deep_fetch=True,
                )
            except Exception as e:
                print("Live web search warning:", e)

        # 3E. Route: Syllabus-First Check for Academic/General Queries, else General AI Knowledge
        elif route == 'general_ai':
            try:
                from ai.syllabus_rag import match_syllabus_topic, retrieve_subject_notes
                syllabus_match = match_syllabus_topic(resolved_query)
                if syllabus_match:
                    route = 'syllabus_rag'
                    doc_context, doc_sources, doc_relevance = retrieve_subject_notes(
                        resolved_query, syllabus_match, top_k=8 if format_info.get('is_detailed') else 6
                    )
                    if not doc_context:
                        web_context, web_citations = search_web_knowledge(
                            _prepare_web_search_query(resolved_query), max_results=4, deep_fetch=True
                        )
            except Exception as sym_err:
                print("Syllabus matching note:", sym_err)

        # Assemble clean context for Grok LLM
        combined_context = ""
        if route == 'syllabus_rag' and syllabus_match:
            cc = f" ({syllabus_match['course_code']})" if syllabus_match.get('course_code') else ""
            un = f"Unit {syllabus_match['unit_number']}: {syllabus_match['unit_title']}" if syllabus_match.get('unit_number') else syllabus_match.get('unit_title', '')
            combined_context += (
                f"MATCHED BCA SYLLABUS:\n"
                f"Semester: {syllabus_match['semester']}\n"
                f"Subject: {syllabus_match['subject']}{cc}\n"
                f"Unit: {un}\n"
                f"Syllabus Topics: {syllabus_match['topics_text'][:700]}\n\n"
            )
            if doc_context:
                combined_context += f"RETRIEVED SEMESTER & SUBJECT NOTES:\n{doc_context}\n\n"
            elif web_context:
                combined_context += f"WEB SEARCH VERIFIED INFORMATION (COLLEGE NOTES MISSING):\n{web_context}\n\n"
        elif route == 'uploaded_doc':
            if doc_context:
                combined_context += f"UPLOADED DOCUMENT EXCERPTS:\n{doc_context}\n\n"
            if web_context:
                combined_context += f"ADDITIONAL INFORMATION (WEB RESEARCH):\n{web_context}\n\n"
        elif route in ('college_rag', 'hybrid_college_web'):
            if portal_context:
                combined_context += f"VERIFIED COLLEGE PORTAL DATA:\n{portal_context}\n\n"
            if doc_context:
                combined_context += f"RETRIEVED COLLEGE DOCUMENTS:\n{doc_context}\n\n"
            if syllabus_outline:
                combined_context += f"SYLLABUS TOPIC GUIDE (EXPAND INTO CLEAR NOTES):\n{syllabus_outline[:1400]}\n\n"
            if web_context:
                combined_context += f"WEB SEARCH REFERENCES:\n{web_context}\n\n"
        elif route == 'web_search':
            if web_context:
                combined_context += f"WEB SEARCH VERIFIED INFORMATION:\n{web_context}\n\n"

        # Combine verified sources cleanly (portal + docs + web citations)
        all_sources = list(portal_sources) + list(doc_sources)
        if web_citations and (
            route in ('web_search', 'hybrid_college_web')
            or (route == 'syllabus_rag' and not doc_sources)
            or (route == 'uploaded_doc' and doc_relevance in ('partial', 'none'))
            or (notes_mode and not doc_sources)
        ):
            for cit in web_citations:
                all_sources.append({
                    'name': cit.get('title', 'Web Reference'),
                    'source': cit.get('source', 'Web Search'),
                    'url': cit.get('url', ''),
                    'score': 0.85,
                })

        # 3F. Live Workspace Connectors (GitHub Repo, Public URL Reader, ArXiv Papers, Canva Slide Mode)
        active_connectors = data.get('connectors') or session.get('connectors') or {}
        if isinstance(active_connectors, dict):
            if active_connectors.get('canva_mode'):
                format_info['canva_mode'] = True
            from ai.connectors import fetch_github_repo_context, fetch_arxiv_context, fetch_url_reader_context
            conn_blocks = []
            if active_connectors.get('github_enabled') and active_connectors.get('github_repo'):
                gh_ctx, gh_cit = fetch_github_repo_context(active_connectors['github_repo'])
                if gh_ctx:
                    conn_blocks.append(gh_ctx)
                if gh_cit:
                    all_sources.append(gh_cit)
            if active_connectors.get('url_enabled') and active_connectors.get('url_target'):
                u_ctx, u_cit = fetch_url_reader_context(active_connectors['url_target'])
                if u_ctx:
                    conn_blocks.append(u_ctx)
                if u_cit:
                    all_sources.append(u_cit)
            if active_connectors.get('arxiv_enabled'):
                ax_ctx, ax_cits = fetch_arxiv_context(resolved_query, max_results=3)
                if ax_ctx:
                    conn_blocks.append(ax_ctx)
                for ac in ax_cits:
                    all_sources.append(ac)
            if conn_blocks:
                combined_context = (combined_context + "\n\n" + "\n\n".join(conn_blocks)).strip()

        # Special guard: if web_search route failed to fetch any live info, don't let LLM guess current facts
        if route == 'web_search' and not web_context:
            no_web_msg = (
                "I could not verify live information from web search right now due to a temporary search/network issue.\n\n"
                "Please check your internet connection and try again, or rephrase your query with more specific terms."
            )
            assistant_msg = ChatHistory(
                session_id=session['chat_session_id'],
                student_id=student.id,
                conversation_id=conv_id,
                role='assistant',
                content=no_web_msg,
                created_at=datetime.utcnow()
            )
            db.session.add(assistant_msg)
            db.session.commit()
            return jsonify({
                'response': no_web_msg,
                'sources': [],
                'message_id': assistant_msg.id,
                'conversation_id': conv_id,
                'conversation_title': conv_title,
                'wants_pdf': format_info.get('wants_pdf', False),
            })

        # Safety net: if a valid BCA Semester 1-6 was asked and retrieval returned empty, load Semester overview docs
        if route == 'college_rag' and not combined_context.strip() and intent.get('sem_num'):
            from ai.syllabus_rag import retrieve_all_semester_notes
            sem_ctx, sem_srcs, _ = retrieve_all_semester_notes(intent['sem_num'], resolved_query, top_k=10)
            if sem_ctx:
                combined_context = f"RETRIEVED SEMESTER {intent['sem_num']} COLLEGE MATERIALS:\n{sem_ctx}"
                all_sources = sem_srcs

        # Special guard: if college_rag has NO verified portal/doc data at all
        if route == 'college_rag' and not combined_context.strip():
            no_college_msg = (
                "I do not have verified information on this specific college detail in the NCSC knowledge base or portal records.\n\n"
                "Please upload the relevant official document in the Knowledge Base or verify directly with the "
                "**NCSC BCA Department office at Zadeshwar Road, Bharuch** (https://new.narmadacollege.ac.in/)."
            )
            assistant_msg = ChatHistory(
                session_id=session['chat_session_id'],
                student_id=student.id,
                conversation_id=conv_id,
                role='assistant',
                content=no_college_msg,
                created_at=datetime.utcnow()
            )
            db.session.add(assistant_msg)
            db.session.commit()
            return jsonify({
                'response': no_college_msg,
                'sources': [],
                'message_id': assistant_msg.id,
                'conversation_id': conv_id,
                'conversation_title': conv_title,
                'wants_pdf': False,
            })

        # 4. Call xAI Grok LLM
        response, error = get_grok_response(
            user_message,
            combined_context,
            messages,
            resolved_query=resolved_query if was_rewritten else None,
            notes_mode=notes_mode,
            resolved_subjects=intent.get('resolved_subjects'),
            route=route,
            doc_relevance=doc_relevance,
            format_info=format_info,
            syllabus_meta=syllabus_match,
        )

        # 5. Structured Fallback if Grok API is unavailable / uncredited
        if error or not response:
            fallback_ctx = combined_context
            if route == 'general_ai' and not fallback_ctx:
                try:
                    if format_info.get('is_comparison'):
                        left, right = _extract_comparison_targets(resolved_query)
                        if left and right:
                            lt, lc, _ = search_wikipedia(left, max_sections=3)
                            rt, rc, _ = search_wikipedia(right, max_sections=3)
                            fallback_ctx = f"LEFT_TOPIC:\n{lt}\n\nRIGHT_TOPIC:\n{rt}"
                            for c in (lc, rc):
                                if c and c.get('url'):
                                    web_citations.append(c)
                                    all_sources.append({
                                        'name': c['title'],
                                        'source': c['source'],
                                        'url': c['url'],
                                        'score': 0.85,
                                    })
                    if not fallback_ctx:
                        wt, wc, _ = search_wikipedia(resolved_query, max_sections=6 if format_info.get('is_detailed') else 4)
                        if wt:
                            fallback_ctx = wt
                            if wc and wc.get('url'):
                                web_citations.append(wc)
                                all_sources.append({
                                    'name': wc['title'],
                                    'source': wc['source'],
                                    'url': wc['url'],
                                    'score': 0.85,
                                })
                except Exception as fe:
                    print("General AI Wikipedia fallback warning:", fe)

            if fallback_ctx or portal_context or doc_context or web_context or syllabus_outline:
                if route == 'uploaded_doc' and doc_relevance == 'none' and web_context:
                    # Clearly disclose missing answer in uploaded document + verified web research
                    web_formatted = format_structured_rag_response(
                        resolved_query,
                        web_context,
                        web_citations,
                        route='web_search' if routing['is_time_sensitive'] else 'general_ai',
                        web_context=web_context,
                        format_info=format_info,
                        web_citations=web_citations,
                    )
                    doc_names = ", ".join(d.original_name for d in conv_docs) or "your uploaded document"
                    synthesized_text = (
                        f"### Notice on Uploaded Document ({doc_names})\n"
                        "The uploaded document does not contain a direct answer to this question.\n\n"
                        "### Verified Information from Web Search\n"
                        + re.sub(r"^##\s+[^\n]+\n+", "", web_formatted)
                    )
                else:
                    synthesized_text = format_structured_rag_response(
                        resolved_query,
                        portal_context or fallback_ctx or doc_context or web_context or syllabus_outline,
                        all_sources,
                        route=route,
                        doc_context=doc_context,
                        web_context=web_context,
                        doc_relevance=doc_relevance,
                        format_info=format_info,
                        web_citations=web_citations,
                        syllabus_meta=syllabus_match,
                    )

                assistant_msg = ChatHistory(
                    session_id=session['chat_session_id'],
                    student_id=student.id,
                    conversation_id=conv_id,
                    role='assistant',
                    content=synthesized_text,
                    sources_json=json.dumps(all_sources),
                    created_at=datetime.utcnow()
                )
                db.session.add(assistant_msg)
                db.session.commit()
                return jsonify({
                    'response': synthesized_text,
                    'sources': all_sources,
                    'message_id': assistant_msg.id,
                    'conversation_id': conv_id,
                    'conversation_title': conv_title,
                    'wants_pdf': format_info.get('wants_pdf', False),
                })
            else:
                err_low = str(error or "").lower()
                if "429" in err_low or "rate limit" in err_low or "tokens per day" in err_low:
                    no_info_msg = (
                        "The AI model has temporarily reached its daily/minute rate limit (429). "
                        "Please wait a moment and try again, or ask a question with a document/syllabus topic attached."
                    )
                else:
                    no_info_msg = (
                        "I could not find verified information for this query right now. "
                        "Please check your network/API configuration or try rephrasing your question."
                    )
                assistant_msg = ChatHistory(
                    session_id=session['chat_session_id'],
                    student_id=student.id,
                    conversation_id=conv_id,
                    role='assistant',
                    content=no_info_msg,
                    created_at=datetime.utcnow()
                )
                db.session.add(assistant_msg)
                db.session.commit()
                return jsonify({
                    'response': no_info_msg,
                    'sources': [],
                    'message_id': assistant_msg.id,
                    'conversation_id': conv_id,
                    'conversation_title': conv_title,
                    'wants_pdf': False,
                })

        # Save Grok response to history
        assistant_msg = ChatHistory(
            session_id=session['chat_session_id'],
            student_id=student.id,
            conversation_id=conv_id,
            role='assistant',
            content=response,
            sources_json=json.dumps(all_sources),
            created_at=datetime.utcnow()
        )
        db.session.add(assistant_msg)
        db.session.commit()

        return jsonify({
            'response': response,
            'sources': all_sources,
            'message_id': assistant_msg.id,
            'conversation_id': conv_id,
            'conversation_title': conv_title,
            'wants_pdf': format_info.get('wants_pdf', False),
            'wants_pptx': format_info.get('wants_pptx', False),
        })

    except Exception as e:
        return jsonify({'error': str(e)}), 500

def _resolve_export_payload(student):
    """Shared helper to safely load assistant message content, title & sources for PDF/TXT export."""
    data = request.get_json() or {}
    msg_id = data.get('message_id')
    markdown_text = ''
    sources = []
    title = (data.get('title') or '').strip()

    if msg_id:
        msg = ChatHistory.query.filter_by(id=msg_id, student_id=student.id, role='assistant').first()
        if not msg:
            return None, None, None, (jsonify({'error': 'Message not found.'}), 404)
        markdown_text = msg.content
        if msg.sources_json:
            try:
                sources = json.loads(msg.sources_json)
            except Exception:
                sources = []
    else:
        markdown_text = (data.get('content') or '').strip()
        sources = data.get('sources') or []

    if not markdown_text:
        return None, None, None, (jsonify({'error': 'No notes content available to export.'}), 400)

    return markdown_text, title, sources, None


@ai_bp.route('/download-pdf', methods=['POST'])
def download_notes_pdf():
    """Exports any assistant answer / generated study notes as a formatted A4 PDF."""
    student = _get_current_student()
    if not student:
        return jsonify({'error': 'Authentication required.', 'auth_required': True}), 401

    markdown_text, title, sources, err_resp = _resolve_export_payload(student)
    if err_resp:
        return err_resp

    from ai.pdf_exporter import generate_notes_pdf
    pdf_buf, filename = generate_notes_pdf(markdown_text, title=title or None, sources=sources)
    return send_file(
        pdf_buf,
        mimetype='application/pdf',
        as_attachment=True,
        download_name=filename
    )


@ai_bp.route('/download-txt', methods=['POST'])
def download_notes_txt():
    """Exports any assistant answer / generated study notes as a clean plain-text (.txt) file."""
    student = _get_current_student()
    if not student:
        return jsonify({'error': 'Authentication required.', 'auth_required': True}), 401

    markdown_text, title, sources, err_resp = _resolve_export_payload(student)
    if err_resp:
        return err_resp

    from ai.pdf_exporter import generate_notes_txt
    txt_buf, filename = generate_notes_txt(markdown_text, title=title or None, sources=sources)
    return send_file(
        txt_buf,
        mimetype='text/plain; charset=utf-8',
        as_attachment=True,
        download_name=filename
    )


@ai_bp.route('/download-pptx', methods=['POST'])
def download_notes_pptx():
    """Exports any assistant answer / generated slides as a styled 16:9 PowerPoint (.pptx) deck."""
    student = _get_current_student()
    if not student:
        return jsonify({'error': 'Authentication required.', 'auth_required': True}), 401

    markdown_text, title, sources, err_resp = _resolve_export_payload(student)
    if err_resp:
        return err_resp

    from ai.ppt_exporter import generate_notes_pptx
    pptx_buf, filename = generate_notes_pptx(markdown_text, title=title or None, sources=sources)
    return send_file(
        pptx_buf,
        mimetype='application/vnd.openxmlformats-officedocument.presentationml.presentation',
        as_attachment=True,
        download_name=filename
    )

@ai_bp.route('/feedback', methods=['POST'])
def submit_feedback():
    """Stores student thumbs-up / thumbs-down feedback on an assistant answer."""
    try:
        student = _get_current_student()
        if not student:
            return jsonify({'error': 'Authentication required.', 'auth_required': True}), 401
        if 'chat_session_id' not in session:
            session['chat_session_id'] = str(uuid.uuid4())
        data = request.get_json() or {}
        rating = data.get('rating', '').strip().lower()
        msg_id = data.get('message_id')
        if rating not in ('up', 'down'):
            return jsonify({'error': 'Invalid feedback rating'}), 400

        fb = ChatFeedback.query.filter_by(
            session_id=session['chat_session_id'],
            message_id=msg_id
        ).first() if msg_id else None

        if fb:
            fb.rating = rating
        else:
            fb = ChatFeedback(
                session_id=session['chat_session_id'],
                message_id=msg_id,
                rating=rating,
                created_at=datetime.utcnow()
            )
            db.session.add(fb)
        db.session.commit()
        return jsonify({'success': True, 'rating': rating})
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@ai_bp.route('/clear', methods=['POST'])
def clear_chat():
    student = _get_current_student()
    if not student:
        return jsonify({'error': 'Authentication required.', 'auth_required': True}), 401
    # Delete active conversation if selected, otherwise just reset to a fresh thread
    conv_id = session.pop('conversation_id', None)
    if conv_id:
        conv = ChatConversation.query.filter_by(id=conv_id, student_id=student.id).first()
        if conv:
            ChatHistory.query.filter_by(conversation_id=conv.id, student_id=student.id).delete()
            db.session.delete(conv)
            db.session.commit()
    return jsonify({'success': True})


@ai_bp.route('/render-diagram', methods=['POST'])
def render_diagram():
    """Renders a Mermaid diagram to crisp inline SVG on the backend (used as local fallback)."""
    student = _get_current_student()
    if not student:
        return jsonify({'error': 'Authentication required.', 'auth_required': True}), 401
    data = request.get_json() or {}
    code = (data.get('code') or '').strip()
    if not code:
        return jsonify({'error': 'Diagram code is empty.'}), 400
    try:
        from ai.diagram_renderer import render_mermaid_to_svg
        svg = render_mermaid_to_svg(code)
        if not svg:
            return jsonify({'error': 'Could not parse diagram.'}), 422
        return jsonify({'svg': svg})
    except Exception as e:
        return jsonify({'error': str(e)}), 500
