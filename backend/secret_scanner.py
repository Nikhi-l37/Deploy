"""
Deploy — Shared Secret Redaction & Repo Scanner

Provides:
1. redact(text)       -> masks secrets in text (used by AI context & logs).
2. mask_value(val)    -> creates a short masked preview (never leaks full secret).
3. scan_repo(path)    -> scans a cloned repository for .env files, key files, and hardcoded secrets.
"""
import os
import re
from typing import Any

# ---------------------------------------------------------------------------
# Secret patterns & redaction
# ---------------------------------------------------------------------------

# (compiled_regex, redaction_label, finding_type, severity, human_label)
_TOKEN_RULES: list[tuple[re.Pattern, str, str, str, str]] = [
    (
        re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----"),
        "[REDACTED:private_key]",
        "private_key",
        "critical",
        "Private key block",
    ),
    (
        re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b"),
        "[REDACTED:github_token]",
        "api_key",
        "critical",
        "GitHub personal/OAuth token",
    ),
    (
        re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"),
        "[REDACTED:github_token]",
        "api_key",
        "critical",
        "GitHub fine-grained PAT",
    ),
    (
        re.compile(r"\b(?:sk|rk)_live_[A-Za-z0-9]{16,}\b"),
        "[REDACTED:stripe_key]",
        "api_key",
        "critical",
        "Stripe live secret key",
    ),
    (
        re.compile(r"\b(?:sk|pk|rk)_(?:live|test)_[A-Za-z0-9]{16,}\b"),
        "[REDACTED:stripe_key]",
        "api_key",
        "warning",
        "Stripe key",
    ),
    (
        re.compile(r"\bsk-[A-Za-z0-9_-]{16,}"),
        "[REDACTED:api_key]",
        "api_key",
        "critical",
        "API secret key (sk-...)",
    ),
    (
        re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
        "[REDACTED:aws_access_key]",
        "api_key",
        "critical",
        "AWS Access Key ID",
    ),
    (
        re.compile(r"\bAIza[0-9A-Za-z_-]{30,}"),
        "[REDACTED:google_api_key]",
        "api_key",
        "warning",
        "Google / Firebase API key",
    ),
    (
        re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}"),
        "[REDACTED:slack_token]",
        "api_key",
        "critical",
        "Slack token",
    ),
    (
        re.compile(r"eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"),
        "[REDACTED:jwt]",
        "api_key",
        "warning",
        "JWT / Supabase token",
    ),
]

# Keep backward-compatible tuple list for redaction
_TOKEN_PATTERNS = [(pat, repl) for pat, repl, _, _, _ in _TOKEN_RULES]

# user:password@ inside connection strings -> keep scheme/user/host, hide password
_CONN_STRING = re.compile(r"\b([a-zA-Z][a-zA-Z0-9+.-]*://)([^:/@\s]+):([^@\s/]+)@")

# KEY=value or KEY: "value" (env-file or JS/Python config style)
_ENV_ASSIGN = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*)(\s*=\s*)([\"']?)([^\s\"']+)(\3)")
_CODE_ASSIGN = re.compile(
    r"""\b([A-Za-z_][A-Za-z0-9_]*)\s*[:=]\s*["']([A-Za-z0-9+/=._-]{10,})["']"""
)

# Key names that indicate the value is a secret
_SECRET_KEY_NAME = re.compile(
    r"(SECRET|TOKEN|PASSWORD|PASSWD|PWD|PRIVATE|CREDENTIAL|API_?KEY|ACCESS_?KEY|AUTH_?KEY|_KEY$|^KEY$|SIGNING|SALT|FERNET|SERVICE_ROLE|ANON)",
    re.IGNORECASE,
)

# Values that are code references or literals, not secrets
_CODE_REFERENCE = re.compile(
    r"^(process\.env|os\.environ|os\.getenv|import\.meta|req\.|request\.|self\.|this\.|config\.|settings\.|env\.|\$)"
    r"|\("
    r"|^[A-Za-z_]\w*(\.\w+)+;?$"
)
_LITERALS = {"true", "false", "null", "none", "undefined", "''", '""'}

_PLACEHOLDER_PATTERNS = re.compile(
    r"^(your[_-]|my[_-]|example([_-]|$)|placeholder|changeme|change[_-]?(me|this)|replace[_-]|insert[_-]|"
    r"enter[_-]|put[_-]|dummy([_-]|$)|fake([_-]|$)|sample([_-]|$)|test[_-]?key$|xxx+$|yyy+$|zzz+$|\*+$|<[^>]+>$|\$\{[^}]+\}$|123456)",
    re.IGNORECASE,
)


def mask_value(value: str) -> str:
    """Returns a short masked preview so raw secrets are never exposed."""
    if not value:
        return "****"
    cleaned = value.strip()
    if len(cleaned) <= 8:
        return "****"
    return f"{cleaned[:4]}****{cleaned[-3:]}"


def _is_placeholder(value: str) -> bool:
    v = value.strip().strip("\"'").strip()
    if not v or len(v) < 6:
        return True
    if v.lower() in _LITERALS:
        return True
    if _CODE_REFERENCE.search(v):
        return True
    if _PLACEHOLDER_PATTERNS.match(v):
        return True
    # Single repeated character like "aaaaaaaa"
    if len(set(v)) <= 2:
        return True
    return False


def _redact_env_assign(match: re.Match) -> str:
    key, sep, quote, value, _ = match.groups()
    if value.startswith("[REDACTED"):
        return match.group(0)
    if "://" in value:
        return match.group(0)
    if not quote and (value.lower().rstrip(";") in _LITERALS or _CODE_REFERENCE.search(value)):
        return match.group(0)
    if _SECRET_KEY_NAME.search(key):
        return f"{key}{sep}{quote}[REDACTED]{quote}"
    return match.group(0)


def redact(text: str) -> tuple[str, int]:
    """Masks secrets in text. Returns (redacted_text, number_of_redactions)."""
    if not text:
        return text or "", 0
    count = 0

    for pattern, replacement in _TOKEN_PATTERNS:
        text, n = pattern.subn(replacement, text)
        count += n

    text, n = _CONN_STRING.subn(r"\1\2:[REDACTED]@", text)
    count += n

    before = text
    text = _ENV_ASSIGN.sub(_redact_env_assign, text)
    if text != before:
        count += text.count("[REDACTED]") - before.count("[REDACTED]")

    return text, count


# ---------------------------------------------------------------------------
# Repository scanner
# ---------------------------------------------------------------------------

_SKIP_DIRS = {
    ".git", "node_modules", "venv", ".venv", "__pycache__", "dist", "build",
    ".next", ".nuxt", ".output", "coverage", "vendor", ".cache", "target",
}

_SKIP_EXTENSIONS = {
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".ico", ".bmp",
    ".woff", ".woff2", ".ttf", ".eot", ".otf",
    ".mp3", ".mp4", ".wav", ".mov", ".avi", ".webm",
    ".zip", ".tar", ".gz", ".rar", ".7z",
    ".pdf", ".pptx", ".docx", ".xlsx",
    ".pyc", ".pyo", ".so", ".dll", ".exe", ".bin", ".lock",
}

_SKIP_FILENAMES = {
    "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "bun.lockb",
    "poetry.lock", "pipfile.lock", "cargo.lock", "go.sum", "composer.lock",
}

_EXAMPLE_ENV_NAMES = {
    ".env.example", ".env.sample", ".env.template", ".env.dist", ".env.defaults",
}

_KEY_FILE_EXTENSIONS = {".pem", ".key", ".p12", ".pfx", ".jks", ".keystore"}
_KEY_FILENAMES = {"id_rsa", "id_ed25519", "id_dsa", "id_ecdsa"}

_MAX_FILE_BYTES = 512 * 1024
_MAX_FINDINGS = 50


def _is_env_file(filename: str) -> bool:
    low = filename.lower()
    if low in _EXAMPLE_ENV_NAMES:
        return False
    return low == ".env" or low.startswith(".env.")


def _is_credential_file(filename: str) -> bool:
    low = filename.lower()
    if low in _KEY_FILENAMES:
        return True
    _, ext = os.path.splitext(low)
    if ext in _KEY_FILE_EXTENSIONS:
        return True
    if low.endswith(".json") and (
        "serviceaccount" in low or "service_account" in low or "firebase-adminsdk" in low
    ):
        return True
    return False


def _is_binary_bytes(sample: bytes) -> bool:
    return b"\x00" in sample


def _parse_env_keys(content: str) -> list[tuple[int, str, str]]:
    """Extracts (line_no, key, value) pairs from an env-formatted file."""
    pairs = []
    for idx, line in enumerate(content.splitlines(), start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, _, val = stripped.partition("=")
        key = key.strip()
        if key.startswith("export "):
            key = key[7:].strip()
        val = val.strip().strip("\"'").strip()
        if key:
            pairs.append((idx, key, val))
    return pairs


def scan_repo(repo_path: str, project_type: str | None = None) -> dict[str, Any]:
    """
    Scans a cloned repository for committed .env files, private keys, and hardcoded API keys.
    Returns masked findings (never returns raw secret values).
    """
    findings: list[dict[str, Any]] = []
    seen: set[tuple[str, int, str]] = set()
    env_files: list[str] = []
    scanned_files = 0

    def add_finding(
        rel_path: str,
        line: int,
        finding_type: str,
        severity: str,
        message: str,
        key_name: str | None = None,
        preview: str | None = None,
    ):
        if len(findings) >= _MAX_FINDINGS:
            return
        dedup_key = (rel_path, line, key_name or finding_type)
        if dedup_key in seen:
            return
        seen.add(dedup_key)
        findings.append({
            "file": rel_path,
            "line": line,
            "type": finding_type,
            "severity": severity,
            "key_name": key_name,
            "preview": preview,
            "message": message,
        })

    for root, dirs, files in os.walk(repo_path):
        # Prune ignored directories in-place
        dirs[:] = [d for d in dirs if d not in _SKIP_DIRS and not d.startswith(".git")]

        for fname in files:
            low_name = fname.lower()
            if low_name in _SKIP_FILENAMES or low_name.endswith(".min.js") or low_name.endswith(".min.css"):
                continue

            full_path = os.path.join(root, fname)
            rel_path = os.path.relpath(full_path, repo_path).replace("\\", "/")
            _, ext = os.path.splitext(low_name)

            if ext in _SKIP_EXTENSIONS:
                continue

            # 1. Check .env files
            is_env = _is_env_file(fname)
            if is_env:
                env_files.append(rel_path)
                add_finding(
                    rel_path=rel_path,
                    line=1,
                    finding_type="env_file",
                    severity="critical",
                    message=f"Committed env file '{rel_path}' exposes variables in a public repo.",
                )

            # 2. Check credential/key files
            if _is_credential_file(fname):
                add_finding(
                    rel_path=rel_path,
                    line=1,
                    finding_type="credential_file",
                    severity="critical",
                    message=f"Sensitive credential/key file '{rel_path}' committed to repository.",
                )

            # Read file content for pattern scanning
            try:
                if os.path.getsize(full_path) > _MAX_FILE_BYTES:
                    continue
                with open(full_path, "rb") as fb:
                    raw = fb.read()
                if _is_binary_bytes(raw[:2048]):
                    continue
                content = raw.decode("utf-8", errors="ignore")
            except Exception:
                continue

            scanned_files += 1
            is_example_env = low_name in _EXAMPLE_ENV_NAMES
            is_doc_file = ext in {".md", ".rst", ".txt"}

            # 3. Special handling for .env files — inspect each key inside
            if is_env:
                for line_no, k_name, val in _parse_env_keys(content):
                    if _is_placeholder(val):
                        continue
                    if project_type == "frontend" and k_name.startswith(("VITE_", "REACT_APP_", "NEXT_PUBLIC_")):
                        if _SECRET_KEY_NAME.search(k_name):
                            add_finding(
                                rel_path=rel_path,
                                line=line_no,
                                finding_type="frontend_secret_prefix",
                                severity="critical",
                                key_name=k_name,
                                preview=mask_value(val),
                                message=(
                                    f"'{k_name}' in '{rel_path}' uses a public browser prefix and looks like a secret — "
                                    "browser users can see VITE_/REACT_APP_/NEXT_PUBLIC_ values."
                                ),
                            )
                            continue
                    add_finding(
                        rel_path=rel_path,
                        line=line_no,
                        finding_type="secret_assignment",
                        severity="critical" if _SECRET_KEY_NAME.search(k_name) else "warning",
                        key_name=k_name,
                        preview=mask_value(val),
                        message=f"Variable '{k_name}' found in committed '{rel_path}'.",
                    )
                continue

            # 3b. For .env.example / template files, still catch real secret values & DB passwords (while ignoring placeholders)
            if is_example_env:
                for line_no, k_name, val in _parse_env_keys(content):
                    if _SECRET_KEY_NAME.search(k_name) and not _is_placeholder(val) and "://" not in val:
                        add_finding(
                            rel_path=rel_path,
                            line=line_no,
                            finding_type="secret_assignment",
                            severity="warning",
                            key_name=k_name,
                            preview=mask_value(val),
                            message=f"Real-looking secret value for '{k_name}' inside template '{rel_path}'.",
                        )

            # 4. Scan line-by-line for hardcoded tokens, DB credentials, and secret assignments
            for line_no, line_text in enumerate(content.splitlines(), start=1):
                if len(findings) >= _MAX_FINDINGS:
                    break
                stripped = line_text.strip()
                if not stripped:
                    continue

                # High-confidence token prefixes (scanned even in docs/.env.example)
                for pattern, _, ftype, severity, label in _TOKEN_RULES:
                    if ftype == "private_key":
                        continue  # Handled at whole-file level below
                    for m in pattern.finditer(line_text):
                        tok = m.group(0)
                        # Ignore obvious example JWTs in markdown
                        if is_doc_file and ftype == "api_key" and label == "JWT / Supabase token":
                            continue
                        add_finding(
                            rel_path=rel_path,
                            line=line_no,
                            finding_type=ftype,
                            severity=severity,
                            preview=mask_value(tok),
                            message=f"{label} detected in '{rel_path}' (line {line_no}).",
                        )

                # Skip connection-string & code assignment heuristics in docs; check connection strings in .env.example
                if is_doc_file:
                    continue

                # Connection strings with password
                for m in _CONN_STRING.finditer(line_text):
                    scheme, user, pwd = m.groups()
                    if not _is_placeholder(pwd) and pwd.lower() not in {"password", "pass", "pwd", "secret"}:
                        add_finding(
                            rel_path=rel_path,
                            line=line_no,
                            finding_type="connection_string",
                            severity="critical",
                            preview=f"{scheme}{user}:****@...",
                            message=f"Database/service URI with embedded password in '{rel_path}' (line {line_no}).",
                        )

                if is_example_env:
                    continue

                # Secret key = "literal" in code/config
                for m in _CODE_ASSIGN.finditer(line_text):
                    k_name, val = m.groups()
                    if _SECRET_KEY_NAME.search(k_name) and not _is_placeholder(val):
                        if "://" in val:
                            continue
                        add_finding(
                            rel_path=rel_path,
                            line=line_no,
                            finding_type="secret_assignment",
                            severity="warning",
                            key_name=k_name,
                            preview=mask_value(val),
                            message=f"Possible hardcoded secret '{k_name}' in '{rel_path}' (line {line_no}).",
                        )

            # 5. Multi-line private key block check
            priv_pat = _TOKEN_RULES[0][0]
            if priv_pat.search(content):
                add_finding(
                    rel_path=rel_path,
                    line=1,
                    finding_type="private_key",
                    severity="critical",
                    message=f"Private key block found in '{rel_path}'.",
                )

    critical_count = sum(1 for f in findings if f["severity"] == "critical")
    warning_count = sum(1 for f in findings if f["severity"] == "warning")

    return {
        "findings": findings,
        "critical_count": critical_count,
        "warning_count": warning_count,
        "env_files": sorted(set(env_files)),
        "scanned_files": scanned_files,
        "has_issues": len(findings) > 0,
    }
