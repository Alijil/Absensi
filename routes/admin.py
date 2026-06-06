from flask import Blueprint, render_template, redirect, url_for, flash, request, jsonify
from flask_login import login_required, current_user
from werkzeug.security import generate_password_hash
from extensions import db
from models import User, Attendance, LeaveRequest, Department, Announcement
from datetime import datetime, date
from functools import wraps
from sqlalchemy import func

admin_bp = Blueprint('admin', __name__)

def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not current_user.is_authenticated or not current_user.is_admin():
            flash('Akses ditolak. Halaman khusus admin.', 'danger')
            return redirect(url_for('auth.login'))
        return f(*args, **kwargs)
    return decorated

@admin_bp.route('/dashboard')
@login_required
@admin_required
def dashboard():
    today = date.today()
    total_users = User.query.filter_by(role='user', is_active=True).count()
    today_present = Attendance.query.filter_by(date=today, status='hadir').count()
    today_late = Attendance.query.filter_by(date=today, status='terlambat').count()
    pending_leave = LeaveRequest.query.filter_by(status='pending').count()
    
    recent_attendance = db.session.query(Attendance, User)\
        .join(User, Attendance.user_id == User.id)\
        .filter(Attendance.date == today)\
        .order_by(Attendance.check_in.desc()).limit(10).all()
    
    # Chart data: last 7 days attendance
    chart_data = []
    for i in range(6, -1, -1):
        from datetime import timedelta
        d = today - timedelta(days=i)
        count = Attendance.query.filter(
            Attendance.date == d,
            Attendance.status.in_(['hadir', 'terlambat'])
        ).count()
        chart_data.append({'date': d.strftime('%d/%m'), 'count': count})
    
    dept_stats = db.session.query(
        Department.name,
        func.count(User.id).label('total')
    ).join(User, Department.id == User.department_id)\
     .filter(User.is_active == True, User.role == 'user')\
     .group_by(Department.name).all()
    
    announcements = Announcement.query.filter_by(is_active=True)\
        .order_by(Announcement.created_at.desc()).limit(3).all()
    
    return render_template('admin/dashboard.html',
        total_users=total_users, today_present=today_present,
        today_late=today_late, pending_leave=pending_leave,
        recent_attendance=recent_attendance, chart_data=chart_data,
        dept_stats=dept_stats, today=today, announcements=announcements)

# ---- USER MANAGEMENT ----
@admin_bp.route('/users')
@login_required
@admin_required
def users():
    q = request.args.get('q', '')
    dept_id = request.args.get('dept', '')
    query = User.query.filter_by(role='user')
    if q:
        query = query.filter(
            (User.full_name.ilike(f'%{q}%')) | (User.username.ilike(f'%{q}%'))
        )
    if dept_id:
        query = query.filter_by(department_id=int(dept_id))
    users = query.order_by(User.full_name).all()
    departments = Department.query.all()
    return render_template('admin/users.html', users=users, departments=departments, q=q, dept_id=dept_id)

@admin_bp.route('/users/add', methods=['GET', 'POST'])
@login_required
@admin_required
def add_user():
    departments = Department.query.all()
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        email = request.form.get('email', '').strip()
        full_name = request.form.get('full_name', '').strip()
        password = request.form.get('password', '')
        role = request.form.get('role', 'user')
        dept_id = request.form.get('department_id')
        phone = request.form.get('phone', '').strip()
        join_date_str = request.form.get('join_date', '')
        
        if User.query.filter_by(username=username).first():
            flash('Username sudah digunakan.', 'danger')
            return render_template('admin/user_form.html', departments=departments, user=None)
        if User.query.filter_by(email=email).first():
            flash('Email sudah terdaftar.', 'danger')
            return render_template('admin/user_form.html', departments=departments, user=None)
        
        join_date = datetime.strptime(join_date_str, '%Y-%m-%d').date() if join_date_str else date.today()
        user = User(
            username=username, email=email, full_name=full_name,
            password=generate_password_hash(password), role=role,
            department_id=int(dept_id) if dept_id else None,
            phone=phone, join_date=join_date, is_active=True
        )
        db.session.add(user)
        db.session.commit()
        flash(f'User {full_name} berhasil ditambahkan.', 'success')
        return redirect(url_for('admin.users'))
    return render_template('admin/user_form.html', departments=departments, user=None)

@admin_bp.route('/users/edit/<int:user_id>', methods=['GET', 'POST'])
@login_required
@admin_required
def edit_user(user_id):
    user = User.query.get_or_404(user_id)
    departments = Department.query.all()
    if request.method == 'POST':
        user.full_name = request.form.get('full_name', '').strip()
        user.email = request.form.get('email', '').strip()
        user.role = request.form.get('role', 'user')
        dept_id = request.form.get('department_id')
        user.department_id = int(dept_id) if dept_id else None
        user.phone = request.form.get('phone', '').strip()
        user.is_active = request.form.get('is_active') == 'on'
        new_pass = request.form.get('password', '')
        if new_pass:
            user.password = generate_password_hash(new_pass)
        db.session.commit()
        flash(f'User {user.full_name} berhasil diperbarui.', 'success')
        return redirect(url_for('admin.users'))
    return render_template('admin/user_form.html', departments=departments, user=user)

@admin_bp.route('/users/delete/<int:user_id>', methods=['POST'])
@login_required
@admin_required
def delete_user(user_id):
    user = User.query.get_or_404(user_id)
    if user.id == current_user.id:
        flash('Tidak dapat menghapus akun sendiri.', 'danger')
        return redirect(url_for('admin.users'))
    db.session.delete(user)
    db.session.commit()
    flash(f'User {user.full_name} berhasil dihapus.', 'success')
    return redirect(url_for('admin.users'))

# ---- ATTENDANCE MANAGEMENT ----
@admin_bp.route('/absensi')
@login_required
@admin_required
def absensi():
    filter_date = request.args.get('date', date.today().strftime('%Y-%m-%d'))
    filter_dept = request.args.get('dept', '')
    sel_date = datetime.strptime(filter_date, '%Y-%m-%d').date()
    
    query = db.session.query(Attendance, User)\
        .join(User, Attendance.user_id == User.id)\
        .filter(Attendance.date == sel_date)
    if filter_dept:
        query = query.filter(User.department_id == int(filter_dept))
    
    records = query.order_by(User.full_name).all()
    departments = Department.query.all()
    
    # Users yang belum absen
    present_ids = [a.user_id for a, u in records]
    absent_users = User.query.filter(
        User.role == 'user', User.is_active == True,
        ~User.id.in_(present_ids)
    ).all()
    
    return render_template('admin/absensi.html',
        records=records, departments=departments,
        filter_date=filter_date, filter_dept=filter_dept,
        absent_users=absent_users, sel_date=sel_date)

@admin_bp.route('/absensi/edit/<int:att_id>', methods=['GET', 'POST'])
@login_required
@admin_required
def edit_absensi(att_id):
    att = Attendance.query.get_or_404(att_id)
    if request.method == 'POST':
        status = request.form.get('status')
        notes = request.form.get('notes', '')
        check_in_str = request.form.get('check_in', '')
        check_out_str = request.form.get('check_out', '')
        att.status = status
        att.notes = notes
        if check_in_str:
            att.check_in = datetime.strptime(check_in_str, '%Y-%m-%dT%H:%M')
        if check_out_str:
            att.check_out = datetime.strptime(check_out_str, '%Y-%m-%dT%H:%M')
        att.calculate_work_hours()
        db.session.commit()
        flash('Data absensi berhasil diperbarui.', 'success')
        return redirect(url_for('admin.absensi'))
    return render_template('admin/absensi_form.html', att=att)

@admin_bp.route('/absensi/manual', methods=['POST'])
@login_required
@admin_required
def manual_absensi():
    user_id = request.form.get('user_id', type=int)
    att_date_str = request.form.get('date')
    status = request.form.get('status', 'hadir')
    
    att_date = datetime.strptime(att_date_str, '%Y-%m-%d').date()
    existing = Attendance.query.filter_by(user_id=user_id, date=att_date).first()
    if existing:
        flash('Absensi untuk pengguna ini sudah ada pada tanggal tersebut.', 'warning')
    else:
        att = Attendance(user_id=user_id, date=att_date, status=status,
                        check_in=datetime.now(), notes='Input manual oleh admin')
        db.session.add(att)
        db.session.commit()
        flash('Absensi manual berhasil ditambahkan.', 'success')
    return redirect(url_for('admin.absensi'))

# ---- LEAVE MANAGEMENT ----
@admin_bp.route('/izin')
@login_required
@admin_required
def izin():
    status_filter = request.args.get('status', 'pending')
    query = LeaveRequest.query
    if status_filter != 'all':
        query = query.filter_by(status=status_filter)
    leaves = query.order_by(LeaveRequest.created_at.desc()).all()
    return render_template('admin/izin.html', leaves=leaves, status_filter=status_filter)

@admin_bp.route('/izin/review/<int:leave_id>', methods=['POST'])
@login_required
@admin_required
def review_izin(leave_id):
    leave = LeaveRequest.query.get_or_404(leave_id)
    action = request.form.get('action')
    admin_notes = request.form.get('admin_notes', '')
    
    if action in ['approved', 'rejected']:
        leave.status = action
        leave.admin_notes = admin_notes
        leave.reviewed_by = current_user.id
        leave.reviewed_at = datetime.now()
        db.session.commit()
        status_text = 'disetujui' if action == 'approved' else 'ditolak'
        flash(f'Permohonan izin {status_text}.', 'success')
    return redirect(url_for('admin.izin'))

# ---- DEPARTMENT MANAGEMENT ----
@admin_bp.route('/departemen')
@login_required
@admin_required
def departemen():
    departments = Department.query.all()
    return render_template('admin/departemen.html', departments=departments)

@admin_bp.route('/departemen/add', methods=['POST'])
@login_required
@admin_required
def add_departemen():
    name = request.form.get('name', '').strip()
    desc = request.form.get('description', '').strip()
    if not name:
        flash('Nama departemen wajib diisi.', 'danger')
    elif Department.query.filter_by(name=name).first():
        flash('Departemen sudah ada.', 'danger')
    else:
        db.session.add(Department(name=name, description=desc))
        db.session.commit()
        flash(f'Departemen {name} berhasil ditambahkan.', 'success')
    return redirect(url_for('admin.departemen'))

@admin_bp.route('/departemen/delete/<int:dept_id>', methods=['POST'])
@login_required
@admin_required
def delete_departemen(dept_id):
    dept = Department.query.get_or_404(dept_id)
    if dept.users:
        flash('Tidak dapat menghapus departemen yang masih memiliki anggota.', 'danger')
    else:
        db.session.delete(dept)
        db.session.commit()
        flash(f'Departemen {dept.name} berhasil dihapus.', 'success')
    return redirect(url_for('admin.departemen'))

# ---- ANNOUNCEMENTS ----
@admin_bp.route('/pengumuman', methods=['GET', 'POST'])
@login_required
@admin_required
def pengumuman():
    if request.method == 'POST':
        title = request.form.get('title', '').strip()
        content = request.form.get('content', '').strip()
        if title and content:
            ann = Announcement(title=title, content=content, author_id=current_user.id)
            db.session.add(ann)
            db.session.commit()
            flash('Pengumuman berhasil dipublikasikan.', 'success')
        else:
            flash('Judul dan konten wajib diisi.', 'danger')
        return redirect(url_for('admin.pengumuman'))
    
    announcements = Announcement.query.order_by(Announcement.created_at.desc()).all()
    return render_template('admin/pengumuman.html', announcements=announcements)

@admin_bp.route('/pengumuman/delete/<int:ann_id>', methods=['POST'])
@login_required
@admin_required
def delete_pengumuman(ann_id):
    ann = Announcement.query.get_or_404(ann_id)
    db.session.delete(ann)
    db.session.commit()
    flash('Pengumuman berhasil dihapus.', 'success')
    return redirect(url_for('admin.pengumuman'))

# ---- LAPORAN ----
@admin_bp.route('/laporan')
@login_required
@admin_required
def laporan():
    month = request.args.get('month', date.today().month, type=int)
    year = request.args.get('year', date.today().year, type=int)
    dept_id = request.args.get('dept', '', type=str)
    
    query = db.session.query(
        User,
        func.count(Attendance.id).label('total_hari'),
        func.sum(func.case((Attendance.status == 'hadir', 1), else_=0)).label('hadir'),
        func.sum(func.case((Attendance.status == 'terlambat', 1), else_=0)).label('terlambat'),
        func.sum(func.case((Attendance.status.in_(['izin', 'sakit']), 1), else_=0)).label('izin'),
        func.sum(func.case((Attendance.status == 'alpha', 1), else_=0)).label('alpha'),
        func.sum(Attendance.work_hours).label('total_jam'),
    ).outerjoin(Attendance, (User.id == Attendance.user_id) &
                (func.strftime('%m', Attendance.date) == f'{month:02d}') &
                (func.strftime('%Y', Attendance.date) == str(year))
    ).filter(User.role == 'user', User.is_active == True)
    
    if dept_id:
        query = query.filter(User.department_id == int(dept_id))
    
    results = query.group_by(User.id).order_by(User.full_name).all()
    departments = Department.query.all()
    
    return render_template('admin/laporan.html',
        results=results, month=month, year=year,
        dept_id=dept_id, departments=departments)