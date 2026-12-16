"""Create a deterministic challenge for isolated Flask test clients."""
import re
from unittest.mock import patch

CAPTCHA_ANSWER = "ABC23"


def account_fields(client, path, **kwargs):
    with patch("auth_captcha.choice", side_effect=iter(CAPTCHA_ANSWER)):
        page = client.get(path, **kwargs)
    assert page.status_code == 200, (path, page.status_code)
    return page, {
        "captcha_id": re.search(rb'name="captcha_id" value="([^"]+)"', page.data).group(1).decode(),
        "csrf_token": re.search(rb'name="csrf_token" value="([^"]+)"', page.data).group(1).decode(),
        "captcha_answer": CAPTCHA_ANSWER,
    }
