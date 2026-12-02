import os
from datetime import timedelta
from dotenv import load_dotenv
load_dotenv()

class Config:
    SECRET_KEY = os.environ.get('SECRET_KEY', 'ncsc-dev-secret-key-change-in-production')
    _raw_db_url = (os.environ.get('DATABASE_URL') or '').strip() or 'sqlite:///ncsc_college.db'
    if _raw_db_url.startswith('postgres://'):
        _raw_db_url = _raw_db_url.replace('postgres://', 'postgresql://', 1)
    SQLALCHEMY_DATABASE_URI = _raw_db_url
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    XAI_API_KEY = (os.environ.get('XAI_API_KEY') or os.environ.get('GROK_API_KEY') or '').strip()
    _is_groq_key = XAI_API_KEY.startswith('gsk_')
    XAI_API_BASE = (
        (os.environ.get('XAI_API_BASE') or '').strip()
        or ('https://api.groq.com/openai/v1' if _is_groq_key else 'https://api.x.ai/v1')
    )
    _env_model = os.environ.get('GROK_MODEL', '')
    GROK_MODEL = (
        'openai/gpt-oss-120b'
        if (_is_groq_key and (not _env_model or _env_model.startswith('grok-')))
        else (_env_model or 'grok-3-mini')
    )
    UPLOAD_FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'uploads')
    KNOWLEDGE_BASE_FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'knowledge_base')
    MAX_CONTENT_LENGTH = 500 * 1024 * 1024  # Increased to 500MB for large files and handbooks
    ALLOWED_EXTENSIONS = {'pdf', 'docx', 'pptx', 'txt', 'zip'}
    ADMIN_USERNAME = os.environ.get('ADMIN_USERNAME', 'admin')
    ADMIN_PASSWORD = os.environ.get('ADMIN_PASSWORD', '')
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = 'Lax'
    SESSION_COOKIE_SECURE = os.environ.get('SESSION_COOKIE_SECURE', 'false').lower() == 'true'
    PERMANENT_SESSION_LIFETIME = timedelta(days=365)
    SESSION_REFRESH_EACH_REQUEST = True
