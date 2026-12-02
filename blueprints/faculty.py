from flask import Blueprint, render_template
faculty_bp = Blueprint('faculty', __name__)

@faculty_bp.route('/')
def index():
    return render_template('faculty.html')
