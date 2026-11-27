"""Client-side sensitive info redaction before anything touches local DB or server."""
import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

SENSITIVE_FILENAMES = {
    ".env",
    ".env.local",
    ".env.production",
    "credentials.json",
    "auth.json",
    "secrets.json",
    "id_rsa",
    "id_ed25519",
}

SENSITIVE_QUERY_WORDS = ("token", "secret", "password", "credential", "auth", "signature", "code", "key", "session")


def redact_text(text: str) -> str:
    if not text:
        return ""
    text = re.sub(
        r"-----BEGIN [^-]*PRIVATE KEY-----[\s\S]*?-----END [^-]*PRIVATE KEY-----",
        "[密钥已遮去]",
        text,
    )
    text = re.sub(r"(?i)\b(?:sk-[A-Za-z0-9_-]{12,}|AKIA[A-Z0-9]{16}|ghp_[A-Za-z0-9]{20,})\b", "[密钥已遮去]", text)
    text = re.sub(
        r"(?i)((?:api[_ -]?key|access[_ -]?token|refresh[_ -]?token|password|passwd|密码|验证码|动态码)(?:是)?\s*[:：=]\s*)[^\s，。；,;]+",
        r"\1[已遮去]",
        text,
    )
    text = re.sub(r"((?:验证码|动态码|校验码)[\s\S]{0,18}?)\b\d{4,8}\b", r"\1[已遮去]", text)
    text = re.sub(r"(?<!\d)1[3-9]\d{9}(?!\d)", "[手机号已遮去]", text)
    return text


def clean_url(value: str) -> str:
    if not value:
        return ""
    try:
        url = urlsplit(value)
        if url.scheme not in {"http", "https"}:
            return value[:1500] if url.scheme == "file" else urlunsplit((url.scheme, url.netloc, url.path, "", ""))[:1500]
        params = [
            (k, "[已遮去]") if any(w in k.lower() for w in SENSITIVE_QUERY_WORDS) else (k, v)
            for k, v in parse_qsl(url.query, keep_blank_values=True)
        ]
        netloc = url.netloc.rsplit("@", 1)[-1]
        return urlunsplit((url.scheme, netloc, url.path, urlencode(params), ""))[:3000]
    except ValueError:
        return "[无法解析的网址]"
