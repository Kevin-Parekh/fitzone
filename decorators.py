from functools import wraps

from flask import abort
from flask_login import current_user, login_required


def admin_required(f):
    """Only logged-in admins. Everyone else gets the 403 page."""
    @wraps(f)
    @login_required
    def wrapper(*args, **kwargs):
        if current_user.role != "admin":
            abort(403)
        return f(*args, **kwargs)
    return wrapper


def member_required(f):
    """Only logged-in members."""
    @wraps(f)
    @login_required
    def wrapper(*args, **kwargs):
        if current_user.role != "member":
            abort(403)
        return f(*args, **kwargs)
    return wrapper
