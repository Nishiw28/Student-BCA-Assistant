from flask import Blueprint, render_template
facilities_bp = Blueprint('facilities', __name__)

@facilities_bp.route('/')
def index():
    return render_template('facilities.html')

@facilities_bp.route('/library')
def library():
    return render_template('library.html')
