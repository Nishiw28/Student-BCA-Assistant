from flask import Blueprint, render_template
admissions_bp = Blueprint('admissions', __name__)

@admissions_bp.route('/')
def index():
    return render_template('admissions.html')

@admissions_bp.route('/scholarships')
def scholarships():
    return render_template('scholarships.html')
