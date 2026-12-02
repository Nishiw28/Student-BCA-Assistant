from flask import Blueprint, render_template, request, jsonify, redirect, url_for, flash, current_app
from flask_login import login_user, logout_user, login_required, current_user
from extensions import db
from models import AdminUser, Document, Enquiry, Announcement, DocumentChunk
from datetime import datetime
import os
import uuid
import threading
from werkzeug.utils import secure_filename

admin_bp = Blueprint('admin', __name__)

def allowed_file(filename, allowed_extensions):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in allowed_extensions

def _find_doc_filepath(doc):
    """Locates a document's physical file in UPLOAD_FOLDER or KNOWLEDGE_BASE_FOLDER."""
    upload_folder = current_app.config.get('UPLOAD_FOLDER')
    kb_folder = current_app.config.get('KNOWLEDGE_BASE_FOLDER')
    if upload_folder:
        p = os.path.join(upload_folder, doc.filename)
        if os.path.exists(p):
            return p
    if kb_folder:
        p = os.path.join(kb_folder, doc.filename)
        if os.path.exists(p):
            return p
    return None

def _background_process_doc(app, doc_id, filepath, ext):
    """Processes heavy/scanned documents in a background thread without blocking HTTP upload."""
    with app.app_context():
        try:
            from ai.rag import process_document
            process_document(doc_id, filepath, ext)
        except Exception as e:
            print(f"Background processing error for doc {doc_id}: {e}")
            doc = db.session.get(Document, doc_id)
            if doc:
                doc.status = 'error'
                db.session.commit()

def _needs_background_processing(filepath, ext):
    """Returns True for large files or scanned PDFs that benefit from background OCR/indexing."""
    try:
        size_bytes = os.path.getsize(filepath)
    except Exception:
        size_bytes = 0
    if size_bytes >= 2 * 1024 * 1024:
        return True
    if ext == 'pdf':
        # Quick check on first 2 pages: if no selectable text, OCR will run
        try:
            import PyPDF2
            with open(filepath, 'rb') as f:
                r = PyPDF2.PdfReader(f)
                sample = ''.join((r.pages[i].extract_text() or '') for i in range(min(2, len(r.pages))))
                if len(sample.strip()) < 30:
                    return True
        except Exception:
            return True
    return False

@admin_bp.route('/')
def index():
    return redirect(url_for('admin.dashboard'))

@admin_bp.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('admin.dashboard'))
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        user = AdminUser.query.filter_by(username=username).first()
        if user and user.check_password(password):
            login_user(user)
            return redirect(url_for('admin.dashboard'))
        flash('Invalid username or password', 'danger')
    return render_template('admin/login.html')

@admin_bp.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('admin.login'))

@admin_bp.route('/dashboard')
@login_required
def dashboard():
    doc_count = Document.query.filter(Document.student_id.is_(None)).count()
    enquiry_count = Enquiry.query.count()
    new_enquiries = Enquiry.query.filter_by(status='new').count()
    announcement_count = Announcement.query.count()
    return render_template('admin/dashboard.html',
        doc_count=doc_count,
        enquiry_count=enquiry_count,
        new_enquiries=new_enquiries,
        announcement_count=announcement_count)

@admin_bp.route('/documents')
@login_required
def documents():
    docs = Document.query.filter(Document.student_id.is_(None)).order_by(Document.uploaded_at.desc()).all()
    return render_template('admin/documents.html', documents=docs)

@admin_bp.route('/upload', methods=['POST'])
@login_required
def upload():
    from flask import current_app
    if 'file' not in request.files:
        return jsonify({'error': 'No file provided'}), 400
    file = request.files['file']
    if file.filename == '':
        return jsonify({'error': 'No file selected'}), 400
    allowed = current_app.config['ALLOWED_EXTENSIONS']
    if not allowed_file(file.filename, allowed):
        return jsonify({'error': 'File type not allowed. Supported formats: PDF, DOCX, TXT, ZIP.'}), 400
    
    filename = secure_filename(file.filename)
    if not filename:
        filename = f"doc_{int(datetime.utcnow().timestamp())}.txt"
        
    unique_name = f"{uuid.uuid4()}_{filename}"
    filepath = os.path.join(current_app.config['UPLOAD_FOLDER'], unique_name)
    file.save(filepath)
    ext = filename.rsplit('.', 1)[1].lower() if '.' in filename else 'txt'
    
    # Handle ZIP archives: extract and batch-index all supported documents inside
    if ext == 'zip':
        try:
            from ai.rag import process_zip_file
            zip_results = process_zip_file(filepath, extract_to_folder=current_app.config['UPLOAD_FOLDER'])
            if not zip_results:
                return jsonify({
                    'error': f'ZIP file "{filename}" was uploaded, but no valid PDF, DOCX, or TXT documents were found inside it.'
                }), 400
            
            total_docs = sum(1 for r in zip_results if r.get('success'))
            total_chunks = sum(r.get('chunks', 0) for r in zip_results if r.get('success'))
            return jsonify({
                'success': True,
                'message': f'ZIP archive "{filename}" processed: extracted and indexed {total_docs} document(s) with {total_chunks} total vector chunks into knowledge base!'
            })
        except Exception as e:
            return jsonify({'error': f'Failed to process ZIP archive: {str(e)}'}), 500
        finally:
            if os.path.exists(filepath):
                try:
                    os.remove(filepath)
                except Exception:
                    pass

    # Handle single document (PDF, DOCX, TXT)
    existing_doc = Document.query.filter_by(original_name=filename).first()
    if existing_doc:
        doc = existing_doc
        # remove old physical file if exists
        old_path = os.path.join(current_app.config['UPLOAD_FOLDER'], doc.filename)
        if os.path.exists(old_path) and old_path != filepath:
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
            original_name=filename,
            file_type=ext,
            status='processing',
            uploaded_at=datetime.utcnow()
        )
        db.session.add(doc)
    db.session.commit()
    
    try:
        if _needs_background_processing(filepath, ext):
            app_obj = current_app._get_current_object()
            t = threading.Thread(target=_background_process_doc, args=(app_obj, doc.id, filepath, ext), daemon=True)
            t.start()
            return jsonify({
                'success': True,
                'processing': True,
                'doc_id': doc.id,
                'message': f'Document "{filename}" uploaded! Extracting text / OCR and indexing vector chunks in background...'
            })
        else:
            from ai.rag import process_document
            success, msg = process_document(doc.id, filepath, ext)
            if success:
                return jsonify({
                    'success': True,
                    'processing': False,
                    'doc_id': doc.id,
                    'message': f'Document "{filename}" uploaded and indexed successfully ({doc.chunk_count} chunks).'
                })
            else:
                return jsonify({'error': f'Document saved ({doc.status}): {msg}', 'doc_id': doc.id}), 400
    except Exception as e:
        doc.status = 'error'
        db.session.commit()
        return jsonify({'error': f'Upload error during chunking/embedding: {str(e)}'}), 500

@admin_bp.route('/documents/status', methods=['GET'])
@login_required
def documents_status():
    """Returns current indexing status and chunk count for live UI polling."""
    docs = Document.query.filter(Document.student_id.is_(None)).order_by(Document.uploaded_at.desc()).all()
    return jsonify({
        'documents': [
            {
                'id': d.id,
                'status': d.status,
                'chunk_count': d.chunk_count
            } for d in docs
        ]
    })

@admin_bp.route('/documents/<int:doc_id>/reprocess', methods=['POST'])
@login_required
def reprocess_document(doc_id):
    """Retries text extraction (including Windows OCR for scanned PDFs) and chunk indexing."""
    doc = Document.query.get_or_404(doc_id)
    filepath = _find_doc_filepath(doc)
    if not filepath:
        doc.status = 'error'
        db.session.commit()
        return jsonify({'error': 'Original file could not be found on server.'}), 404

    doc.status = 'processing'
    db.session.commit()

    app_obj = current_app._get_current_object()
    t = threading.Thread(target=_background_process_doc, args=(app_obj, doc.id, filepath, doc.file_type), daemon=True)
    t.start()
    return jsonify({
        'success': True,
        'processing': True,
        'doc_id': doc.id,
        'message': f'Re-processing "{doc.original_name}" in background...'
    })

@admin_bp.route('/sync-knowledge-base', methods=['POST'])
@login_required
def sync_knowledge_base():
    """Syncs all documents located in the dedicated knowledge_base folder."""
    try:
        from ai.rag import sync_knowledge_base_folder
        synced = sync_knowledge_base_folder()
        new_count = sum(1 for s in synced if s.get('success'))
        return jsonify({
            'success': True,
            'count': len(synced),
            'new_count': new_count,
            'details': synced,
            'message': f'Knowledge base scanned. {new_count} new/updated document(s) indexed.' if synced else 'Knowledge base is already up to date. No new files found.'
        })
    except Exception as e:
        return jsonify({'error': f'Knowledge base sync failed: {str(e)}'}), 500

@admin_bp.route('/documents/<int:doc_id>', methods=['DELETE'])
@login_required
def delete_document(doc_id):
    from flask import current_app
    doc = Document.query.get_or_404(doc_id)
    # Delete chunks
    DocumentChunk.query.filter_by(document_id=doc_id).delete()
    
    # Delete file from upload folder
    filepath = os.path.join(current_app.config['UPLOAD_FOLDER'], doc.filename)
    if os.path.exists(filepath):
        try:
            os.remove(filepath)
        except Exception:
            pass
            
    # Also check knowledge base folder
    kb_folder = current_app.config.get('KNOWLEDGE_BASE_FOLDER')
    if kb_folder:
        kb_path = os.path.join(kb_folder, doc.filename)
        if os.path.exists(kb_path):
            try:
                os.remove(kb_path)
            except Exception:
                pass

    db.session.delete(doc)
    db.session.commit()
    return jsonify({'success': True, 'message': 'Document and its indexed chunks removed.'})

@admin_bp.route('/enquiries')
@login_required
def enquiries():
    all_enquiries = Enquiry.query.order_by(Enquiry.created_at.desc()).all()
    return render_template('admin/enquiries.html', enquiries=all_enquiries)

@admin_bp.route('/enquiries/<int:enquiry_id>/read', methods=['POST'])
@login_required
def mark_enquiry_read(enquiry_id):
    enquiry = Enquiry.query.get_or_404(enquiry_id)
    enquiry.status = 'read'
    db.session.commit()
    return jsonify({'success': True})

@admin_bp.route('/announcements')
@login_required
def announcements():
    all_announcements = Announcement.query.order_by(Announcement.created_at.desc()).all()
    return render_template('admin/announcements.html', announcements=all_announcements)

@admin_bp.route('/announcements', methods=['POST'])
@login_required
def create_announcement():
    data = request.get_json()
    ann = Announcement(
        title=data.get('title', ''),
        content=data.get('content', ''),
        category=data.get('category', 'general'),
        created_at=datetime.utcnow(),
        is_active=True
    )
    db.session.add(ann)
    db.session.commit()
    return jsonify({'success': True, 'id': ann.id})

@admin_bp.route('/announcements/<int:ann_id>', methods=['DELETE'])
@login_required
def delete_announcement(ann_id):
    ann = Announcement.query.get_or_404(ann_id)
    db.session.delete(ann)
    db.session.commit()
    return jsonify({'success': True})
