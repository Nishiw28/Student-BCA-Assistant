from flask import Blueprint, render_template, request, jsonify, current_app
from sqlalchemy import text
from extensions import db
from models import Enquiry, Announcement
from datetime import datetime

main_bp = Blueprint('main', __name__)


@main_bp.route('/health')
def health_check():
    """Lightweight health check endpoint for Render / uptime monitors."""
    db_ok = False
    try:
        db.session.execute(text('SELECT 1'))
        db_ok = True
    except Exception:
        db_ok = False
    status_code = 200 if db_ok else 500
    return jsonify({
        'status': 'ok' if db_ok else 'degraded',
        'app': 'Student BCA Assistant',
        'database': 'connected' if db_ok else 'error',
        'ai_configured': bool(current_app.config.get('XAI_API_KEY')),
    }), status_code

@main_bp.route('/')
def home():
    from blueprints.ai_assistant import render_chat_desk
    return render_chat_desk()

@main_bp.route('/about')
def about():
    return render_template('about.html')

@main_bp.route('/principal')
def principal():
    return render_template('principal.html')

@main_bp.route('/announcements')
def announcements():
    all_announcements = Announcement.query.filter_by(is_active=True).order_by(Announcement.created_at.desc()).all()
    return render_template('announcements.html', announcements=all_announcements)

@main_bp.route('/contact')
def contact():
    return render_template('contact.html')

@main_bp.route('/contact', methods=['POST'])
def contact_submit():
    data = request.get_json()
    enquiry = Enquiry(
        name=data.get('name', ''),
        email=data.get('email', ''),
        phone=data.get('phone', ''),
        course_interest=data.get('course_interest', ''),
        message=data.get('message', ''),
        created_at=datetime.utcnow()
    )
    db.session.add(enquiry)
    db.session.commit()
    return jsonify({'success': True, 'message': 'Thank you! Your enquiry has been submitted.'})
