from flask import Blueprint, render_template
courses_bp = Blueprint('courses', __name__)

@courses_bp.route('/')
def index():
    return render_template('courses.html')

@courses_bp.route('/<course_name>')
def detail(course_name):
    return render_template('course_detail.html', course_name=course_name)
