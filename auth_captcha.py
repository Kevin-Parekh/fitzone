"""Short-lived, single-use CAPTCHA shared by FitZone's account forms."""
from hashlib import sha256
from hmac import compare_digest
from io import BytesIO
from secrets import choice, randbelow, token_urlsafe
from time import time

from flask import abort, request, session
from PIL import Image, ImageDraw, ImageFont

from models import LoginChallenge, db

ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"
LIFETIME = 300


def draw_challenge(code):
    image = Image.new("RGB", (218, 64), "#fff1e9")
    draw = ImageDraw.Draw(image)
    for _ in range(330):
        draw.point((randbelow(218), randbelow(64)), fill="#bd9c8d")
    for _ in range(4):
        draw.line((0, randbelow(64), 217, randbelow(64)), fill="#b48c7b", width=1)
    font = ImageFont.load_default(size=38)
    for index, character in enumerate(code):
        tile = Image.new("RGBA", (47, 48))
        ImageDraw.Draw(tile).text((9, 0), character, font=font, fill="#251710")
        tile = tile.rotate(randbelow(25)-12, resample=Image.Resampling.BICUBIC)
        image.paste(tile, (8 + index * 40, 6 + randbelow(8)), tile)
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def answer_digest(challenge_id, code):
    return sha256(f"{challenge_id}|{code}".encode()).hexdigest()


def issue_challenge(purpose):
    now = int(time())
    binding = session.get("captcha_binding") or token_urlsafe(32)
    session["captcha_binding"] = binding
    challenge_id = token_urlsafe(32)
    code = "".join(choice(ALPHABET) for _ in range(5))
    db.session.execute(db.delete(LoginChallenge).where(LoginChallenge.expires_at <= now))
    db.session.add(LoginChallenge(id=challenge_id, binding=binding, purpose=purpose,
        expires_at=now + LIFETIME, answer_digest=answer_digest(challenge_id, code), image=draw_challenge(code)))
    db.session.commit()
    return challenge_id


def challenge_image(challenge_id):
    row = db.session.get(LoginChallenge, challenge_id)
    if not row or row.used or row.expires_at <= time() or row.binding != session.get("captcha_binding"):
        abort(404)
    return row.image


def verify_challenge(purpose):
    challenge_id = request.form.get("captcha_id", "")
    code = request.form.get("captcha_answer", "").strip().upper()
    binding = session.get("captcha_binding")
    if not binding or not challenge_id or len(challenge_id) > 64:
        return False
    query = db.update(LoginChallenge).where(LoginChallenge.id == challenge_id,
        LoginChallenge.purpose == purpose, LoginChallenge.binding == binding,
        LoginChallenge.expires_at > int(time()), LoginChallenge.used.is_(False))
    result = db.session.execute(query.values(used=True).returning(LoginChallenge.answer_digest))
    expected = result.scalar_one_or_none()
    db.session.commit()
    return bool(expected and len(code) == 5 and compare_digest(expected, answer_digest(challenge_id, code)))
