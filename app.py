from flask import Flask
from extensions import db, login_manager
from models import User
import os

def create_app():
    app = Flask(__name__, template_folder='routes/templates', static_folder='routes/templates/static')
    app.config['SECRET_KEY'] = 'absensi-secret-key-2024'
    app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///absensi.db'
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

    db.init_app(app)
    login_manager.init_app(app)
    login_manager.login_view = 'auth.login'
    login_manager.login_message = 'Silakan login terlebih dahulu.'
    login_manager.login_message_category = 'warning'

    @login_manager.user_loader
    def load_user(user_id):
        return User.query.get(int(user_id))

    from routes.auth import auth_bp
    from routes.admin import admin_bp
    from routes.user import user_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(admin_bp, url_prefix='/admin')
    app.register_blueprint(user_bp, url_prefix='/user')

    with app.app_context():
        db.create_all()
        seed_data()

    return app

def seed_data():
    from models import User, Department
    from werkzeug.security import generate_password_hash
    from datetime import date

    if not Department.query.first():
        depts = [
            Department(name='Engineering', description='Tim pengembang software'),
            Department(name='HRD', description='Human Resource Development'),
            Department(name='Finance', description='Keuangan dan akuntansi'),
            Department(name='Marketing', description='Pemasaran produk'),
        ]
        db.session.add_all(depts)
        db.session.commit()

    if not User.query.filter_by(role='admin').first():
        admin = User(
            username='admin',
            email='admin@absensi.com',
            password=generate_password_hash('admin123'),
            full_name='Administrator',
            role='admin',
            department_id=1,
            join_date=date.today(),
            is_active=True
        )
        db.session.add(admin)

    if not User.query.filter_by(role='user').first():
        users_data = [
            ('budi', 'budi@absensi.com', 'Budi Santoso', 1),
            ('sari', 'sari@absensi.com', 'Sari Dewi', 2),
            ('andi', 'andi@absensi.com', 'Andi Pratama', 3),
        ]
        for uname, email, fullname, dept_id in users_data:
            u = User(
                username=uname, email=email,
                password=generate_password_hash('user123'),
                full_name=fullname, role='user',
                department_id=dept_id, join_date=date.today(), is_active=True
            )
            db.session.add(u)

    db.session.commit()

if __name__ == '__main__':
    app = create_app()
    app.run(debug=True)