from flask import Blueprint, render_template, redirect, url_for, flash, request, jsonify
from flask_login import login_required, current_user
from extensions import db
from models import Attendance, LeaveRequest, Announcement, User
from datetime import datetime, date, timedelta
from sqlalchemy import func

user_bp = Blueprint('user', __name__)

def user_only(f):
    from functools import wraps
    @wraps(f)
    def decorated(*args, **kwargs):
        if current_user.is_admin():
            return redirect(url_for('admin.dashboard'))
        return f(*args, **kwargs)
    return decorated

@user_bp.route('/dashboard')
@login_required
@user_only
def dashboard():
    today = date.today()
    today_attendance = Attendance.query.filter_by(user_id=current_user.id, date=today).first()
    
    month_start = today.replace(day=1)
    month_attendances = Attendance.query.filter(
        Attendance.user_id == current_user.id,
        Attendance.date >= month_start
    ).all()
    
    stats = {
        'hadir': sum(1 for a in month_attendances if a.status == 'hadir'),
        'terlambat': sum(1 for a in month_attendances if a.status == 'terlambat'),
        'izin': sum(1 for a in month_attendances if a.status in ['izin', 'sakit']),
        'total_jam': round(sum(a.work_hours for a in month_attendances), 1),
    }
    
    recent = Attendance.query.filter_by(user_id=current_user.id)\
        .order_by(Attendance.date.desc()).limit(7).all()
    
    pending_leave = LeaveRequest.query.filter_by(user_id=current_user.id, status='pending').count()
    announcements = Announcement.query.filter_by(is_active=True)\
        .order_by(Announcement.created_at.desc()).limit(5).all()
    
    return render_template('user/dashboard.html',
        today=today, today_attendance=today_attendance,
        stats=stats, recent=recent,
        pending_leave=pending_leave, announcements=announcements)

@user_bp.route('/checkin', methods=['POST'])
@login_required
@user_only
def checkin():
    today = date.today()
    existing = Attendance.query.filter_by(user_id=current_user.id, date=today).first()
    if existing:
        flash('Anda sudah melakukan check-in hari ini.', 'warning')
        return redirect(url_for('user.dashboard'))
    
    now = datetime.now()
    # Jam kerja mulai 08:00
    work_start = now.replace(hour=8, minute=0, second=0, microsecond=0)
    status = 'terlambat' if now > work_start else 'hadir'
    
    attendance = Attendance(
        user_id=current_user.id, date=today,
        check_in=now, status=status,
        notes=request.form.get('notes', '')
    )
    db.session.add(attendance)
    db.session.commit()
    flash(f'Check-in berhasil! Status: {status.capitalize()}', 'success')
    return redirect(url_for('user.dashboard'))

@user_bp.route('/checkout', methods=['POST'])
@login_required
@user_only
def checkout():
    today = date.today()
    attendance = Attendance.query.filter_by(user_id=current_user.id, date=today).first()
    if not attendance:
        flash('Anda belum melakukan check-in hari ini.', 'warning')
        return redirect(url_for('user.dashboard'))
    if attendance.check_out:
        flash('Anda sudah melakukan check-out hari ini.', 'warning')
        return redirect(url_for('user.dashboard'))
    
    attendance.check_out = datetime.now()
    attendance.calculate_work_hours()
    db.session.commit()
    flash(f'Check-out berhasil! Total jam kerja: {attendance.work_hours} jam', 'success')
    return redirect(url_for('user.dashboard'))

@user_bp.route('/riwayat')
@login_required
@user_only
def riwayat():
    page = request.args.get('page', 1, type=int)
    month = request.args.get('month', date.today().month, type=int)
    year = request.args.get('year', date.today().year, type=int)
    
    query = Attendance.query.filter_by(user_id=current_user.id)
    if month and year:
        query = query.filter(
            func.strftime('%m', Attendance.date) == f'{month:02d}',
            func.strftime('%Y', Attendance.date) == str(year)
        )
    
    attendances = query.order_by(Attendance.date.desc()).paginate(page=page, per_page=15)
    return render_template('user/riwayat.html', attendances=attendances, month=month, year=year)

@user_bp.route('/izin', methods=['GET', 'POST'])
@login_required
@user_only
def izin():
    if request.method == 'POST':
        leave_type = request.form.get('leave_type')
        start_date = request.form.get('start_date')
        end_date = request.form.get('end_date')
        reason = request.form.get('reason', '').strip()
        
        if not all([leave_type, start_date, end_date, reason]):
            flash('Semua field wajib diisi.', 'danger')
            return redirect(url_for('user.izin'))
        
        start = datetime.strptime(start_date, '%Y-%m-%d').date()
        end = datetime.strptime(end_date, '%Y-%m-%d').date()
        
        if end < start:
            flash('Tanggal akhir tidak boleh sebelum tanggal mulai.', 'danger')
            return redirect(url_for('user.izin'))
        
        leave = LeaveRequest(
            user_id=current_user.id, leave_type=leave_type,
            start_date=start, end_date=end, reason=reason
        )
        db.session.add(leave)
        db.session.commit()
        flash('Permohonan izin berhasil diajukan.', 'success')
        return redirect(url_for('user.izin'))
    
    leaves = LeaveRequest.query.filter_by(user_id=current_user.id)\
        .order_by(LeaveRequest.created_at.desc()).all()
    return render_template('user/izin.html', leaves=leaves)

@user_bp.route('/profil', methods=['GET', 'POST'])
@login_required
@user_only
def profil():
    from werkzeug.security import generate_password_hash, check_password_hash
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'update_profile':
            current_user.full_name = request.form.get('full_name', '').strip()
            current_user.phone = request.form.get('phone', '').strip()
            current_user.address = request.form.get('address', '').strip()
            db.session.commit()
            flash('Profil berhasil diperbarui.', 'success')
        elif action == 'change_password':
            old_pass = request.form.get('old_password')
            new_pass = request.form.get('new_password')
            confirm = request.form.get('confirm_password')
            if not check_password_hash(current_user.password, old_pass):
                flash('Password lama salah.', 'danger')
            elif new_pass != confirm:
                flash('Konfirmasi password tidak cocok.', 'danger')
            elif len(new_pass) < 6:
                flash('Password minimal 6 karakter.', 'danger')
            else:
                current_user.password = generate_password_hash(new_pass)
                db.session.commit()
                flash('Password berhasil diubah.', 'success')
        return redirect(url_for('user.profil'))
    return render_template('user/profil.html')