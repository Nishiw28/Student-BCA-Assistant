import os
from app import app, db
from models import AdminUser

with app.app_context():
    db.create_all()
    admin_username = app.config.get('ADMIN_USERNAME', 'admin')
    admin_password = os.environ.get('ADMIN_PASSWORD') or app.config.get('ADMIN_PASSWORD')
    if not AdminUser.query.filter_by(username=admin_username).first():
        if not admin_password:
            print("ADMIN_PASSWORD is not set in .env; skipping default admin creation.")
        else:
            admin = AdminUser(username=admin_username)
            admin.set_password(admin_password)
            db.session.add(admin)
            db.session.commit()
            print(f"Admin user created: {admin_username}")
    else:
        print("Admin user already exists.")
    print("Database initialized successfully!")
