from flask import Blueprint, render_template
bca_bp = Blueprint('bca', __name__)

@bca_bp.route('/')
def index():
    return render_template('bca.html')
