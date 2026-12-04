"""Credential masking for everything the connectors show to a person or a model: header and body values under secret-looking keys, and
credentials inside free text, are replaced by four bullets plus their last four characters. Builds on the console's raw-text masker."""
import re

from console.integration_views import mask_raw, mask_value

SECRET_KEY = re.compile(r"pass|pwd|secret|token|api[-_]?key|cookie|authorization|sessionid|sso|bearer|csrf|signature", re.I)
NOT_SECRET = ("", "Fetch", "fetch", "X", "Required")


BASIC = re.compile(r"(?i)\bBasic\s+[A-Za-z0-9+/=_\-]{6,}")


def mask_text(s):
    """Free text: credentials to their last four characters, except Basic credentials (base64 of user:password), which show nothing."""
    s = BASIC.sub("Basic ****", s)
    return mask_raw(s).replace("••••****", "Basic ****")


def mask(obj, key=""):
    if isinstance(obj, dict):
        return {k: mask(v, k) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [mask(v, key) for v in obj]
    if isinstance(obj, str):
        if key and SECRET_KEY.search(key) and obj not in NOT_SECRET:
            return "Basic ****" if BASIC.match(obj) else mask_value(obj)
        return mask_text(obj)
    return obj
