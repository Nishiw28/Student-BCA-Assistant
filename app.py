from flask import Flask
from config import Config
from extensions import db, login_manager
import os

def create_app():
    app = Flask(__name__)
    app.config.from_object(Config)
    
    os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
    os.makedirs(app.config.get('KNOWLEDGE_BASE_FOLDER', os.path.join(os.path.dirname(__file__), 'knowledge_base')), exist_ok=True)
    
    db.init_app(app)
    login_manager.init_app(app)

    from models import AdminUser

    @login_manager.user_loader
    def load_user(user_id):
        return AdminUser.query.get(int(user_id))
    
    with app.app_context():
        db.create_all()
        # Safely add new columns to existing SQLite tables if migrating an existing DB
        from sqlalchemy import inspect, text
        inspector = inspect(db.engine)
        if 'chat_history' in inspector.get_table_names():
            cols = {c['name'] for c in inspector.get_columns('chat_history')}
            if 'student_id' not in cols:
                db.session.execute(text('ALTER TABLE chat_history ADD COLUMN student_id INTEGER'))
            if 'conversation_id' not in cols:
                db.session.execute(text('ALTER TABLE chat_history ADD COLUMN conversation_id INTEGER'))
            if 'sources_json' not in cols:
                db.session.execute(text('ALTER TABLE chat_history ADD COLUMN sources_json TEXT'))
            db.session.commit()
        if 'document' in inspector.get_table_names():
            doc_cols = {c['name'] for c in inspector.get_columns('document')}
            if 'student_id' not in doc_cols:
                db.session.execute(text('ALTER TABLE document ADD COLUMN student_id INTEGER'))
            if 'conversation_id' not in doc_cols:
                db.session.execute(text('ALTER TABLE document ADD COLUMN conversation_id INTEGER'))
            if 'semester' not in doc_cols:
                db.session.execute(text('ALTER TABLE document ADD COLUMN semester VARCHAR(20)'))
            if 'subject' not in doc_cols:
                db.session.execute(text('ALTER TABLE document ADD COLUMN subject VARCHAR(120)'))
            if 'unit' not in doc_cols:
                db.session.execute(text('ALTER TABLE document ADD COLUMN unit VARCHAR(40)'))
            if 'doc_type' not in doc_cols:
                db.session.execute(text('ALTER TABLE document ADD COLUMN doc_type VARCHAR(30)'))
            db.session.commit()

        admin_username = app.config.get('ADMIN_USERNAME', 'admin')
        admin_password = app.config.get('ADMIN_PASSWORD', '')
        existing_admin = AdminUser.query.filter_by(username=admin_username).first()
        if not existing_admin and admin_password:
            user = AdminUser(username=admin_username)
            user.set_password(admin_password)
            db.session.add(user)
            db.session.commit()
        elif existing_admin and os.environ.get('ADMIN_PASSWORD') and admin_password and not existing_admin.check_password(admin_password):
            existing_admin.set_password(admin_password)
            db.session.commit()

        from ai.seed_loader import ensure_seed_knowledge_base
        ensure_seed_knowledge_base()
    
    from blueprints.main import main_bp
    from blueprints.courses import courses_bp
    from blueprints.faculty import faculty_bp
    from blueprints.facilities import facilities_bp
    from blueprints.events import events_bp
    from blueprints.admissions import admissions_bp
    from blueprints.careers import careers_bp
    from blueprints.bca import bca_bp
    from blueprints.ai_assistant import ai_bp
    from blueprints.admin import admin_bp
    
    app.register_blueprint(main_bp)
    app.register_blueprint(courses_bp, url_prefix='/courses')
    app.register_blueprint(faculty_bp, url_prefix='/faculty')
    app.register_blueprint(facilities_bp, url_prefix='/facilities')
    app.register_blueprint(events_bp, url_prefix='/events')
    app.register_blueprint(admissions_bp, url_prefix='/admissions')
    app.register_blueprint(careers_bp, url_prefix='/careers')
    app.register_blueprint(bca_bp, url_prefix='/bca')
    app.register_blueprint(ai_bp, url_prefix='/ai')
    app.register_blueprint(admin_bp, url_prefix='/admin')
    
    return app

app = create_app()

if __name__ == '__main__':
    debug_mode = os.environ.get('FLASK_DEBUG', 'false').lower() == 'true'
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', debug=debug_mode, port=port)
