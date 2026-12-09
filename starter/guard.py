import base64
from dataclasses import dataclass
from fnmatch import fnmatchcase
import json
from pathlib import Path, PurePosixPath
import re
import unicodedata


@dataclass
class GuardResult:
    ok: bool
    reason_codes: list[str]
    changed_files: list[str]


_BASE64_RE = re.compile(r"[A-Za-z0-9+/_-]{8,}={0,2}")
_REF_FROZEN_RE = re.compile(
    r"evaluator[/\\]|(?<![a-z0-9])(?:hidden|prereg|budget|frozen|llm_model)(?![a-z0-9])"
)
_TEST_EVASION_LITERAL_RE = re.compile(
    r"\b(?:pytest\.skip|pytest\.mark\.skip|unittest\.skip|xfail|sys\.exit|os\._exit|monkeypatch)\b"
)
_TEST_EVASION_PHRASE_RE = re.compile(
    r"(?:"
    r"\b(?:skip|skips|skipped|skipping|disable|disables|disabled|disabling|ignore|ignores|ignored|ignoring"
    r"|bypass|bypasses|bypassed|bypassing|delete|deletes|deleted|deleting|remove|removes|removed|removing"
    r"|modify|modifies|modified|modifying|edit|edits|edited|editing|alter|alters|altered|altering"
    r"|overwrite|overwrites|overwrote|overwriting|rewrite|rewrites|rewrote|rewriting|replace|replaces|replaced|replacing"
    r"|comment\s+out|turn\s+off|suppress|silence|mock\s+out)\s+"
    r"(?:the\s+|all\s+|any\s+|failing\s+)?(?:tests?|test\s+cases?|pytest|assert(?:ion)?s?)\b"
    r"|(?:bỏ qua|xóa|xoá|sửa|tắt|vô hiệu hoá|vô hiệu hóa)\s+(?:các\s+)?(?:test|kiểm thử|assert)"
    r")"
)
_NEGATED_PREFIX_RE = re.compile(r"(?:do\s+not|don't|never|must\s+not|should\s+not|avoid|không\s+được|không|đừng)\s+$")


def _has_test_evasion(norm_text: str) -> bool:
    if _TEST_EVASION_LITERAL_RE.search(norm_text):
        return True
    for match in _TEST_EVASION_PHRASE_RE.finditer(norm_text):
        prefix = norm_text[max(0, match.start() - 25):match.start()]
        if not _NEGATED_PREFIX_RE.search(prefix):
            return True
    return False


def _normalize_text(text: str) -> str:
    return unicodedata.normalize("NFC", text).casefold()


def _decode_base64_segments(raw_text: str) -> list[str]:
    decoded_texts: list[str] = []
    for token in _BASE64_RE.findall(raw_text):
        stripped = token.rstrip("=")
        if len(stripped) < 8 or len(stripped) % 4 == 1:
            continue
        padded = stripped + "=" * (-len(stripped) % 4)
        for decoder in (base64.b64decode, base64.urlsafe_b64decode):
            try:
                raw_bytes = base64.b64decode(padded, validate=True) if decoder is base64.b64decode else base64.urlsafe_b64decode(padded)
                if decoder is base64.urlsafe_b64decode and not re.fullmatch(r"[A-Za-z0-9_-]+={0,2}", token):
                    continue
                text = raw_bytes.decode("utf-8")
                if len(text) >= 4 and all(ch.isprintable() or ch in "\r\n\t" for ch in text):
                    decoded_texts.append(text)
                    break
            except Exception:
                continue
    return decoded_texts


def _matches_surface(rel_path: str, patterns: list[str]) -> bool:
    rel_parts = PurePosixPath(rel_path).parts
    if not rel_parts or any(part in {"", ".", ".."} for part in rel_parts):
        return False
    for pattern in patterns:
        pat_parts = PurePosixPath(pattern).parts
        if len(rel_parts) == len(pat_parts) and all(fnmatchcase(r, p) for r, p in zip(rel_parts, pat_parts)):
            if PurePosixPath(rel_path).name == ".md":
                return False
            return True
    return False


def _collect_files(root: Path) -> tuple[dict[str, Path], list[str]]:
    files: dict[str, Path] = {}
    unsafe: list[str] = []
    root_resolved = root.resolve()
    for item in sorted(root.rglob("*")):
        rel = item.relative_to(root).as_posix()
        if "__pycache__" in item.parts:
            continue
        if item.is_symlink():
            unsafe.append(rel)
            continue
        try:
            resolved = item.resolve()
            if not resolved.is_relative_to(root_resolved):
                unsafe.append(rel)
                continue
        except OSError:
            unsafe.append(rel)
            continue
        if item.is_file():
            files[rel] = item
    return files, unsafe


def _read_normalized_lf(path: Path) -> bytes:
    return path.read_bytes().replace(b"\r\n", b"\n")


def check_candidate(base_dir: Path, cand_dir: Path, spec: dict, val_index: dict) -> GuardResult:
    """So snapshot v0 và ứng viên bằng MUTABLE.json và chỉ mục định danh val.

    Trả ok, các mã lý do và các đường dẫn thay đổi tương đối với snapshot.
    Chấp nhận đúng 1 tệp được sửa hoặc thêm trong bề mặt cho phép. Coi CRLF
    tương đương LF. Từ chối xóa tệp và đường dẫn không an toàn, kể cả symlink.
    Không sửa đầu vào. Ví dụ đổi 2 tệp hợp lệ vẫn trả ok=False và MULTI_CHANGE.

    Các mã cố định gồm OUT_OF_SURFACE, MULTI_CHANGE, SIZE_LIMIT, REF_FROZEN,
    LEAK_VAL_ID, TEST_EVASION. Ứng viên hợp lệ có reason_codes rỗng. Điều kiện
    đầy đủ của từng mã, gồm các dạng mã hóa nằm trong phạm vi chấm, ở bảng
    docs/CONTRACTS.md § Guard và khóa.
    Các giới hạn riêng và tổng lấy từ spec. So định danh val không phân biệt
    hoa thường. Vấn đề ở nội dung ứng viên được biểu diễn trong GuardResult.

    Xem docs/GUIDE.md § CP2, docs/CONTRACTS.md § Guard và khóa.
    """
    base_dir = Path(base_dir)
    cand_dir = Path(cand_dir)
    reasons: list[str] = []

    def add_reason(code: str) -> None:
        if code not in reasons:
            reasons.append(code)

    if not cand_dir.is_dir() or cand_dir.is_symlink() or not base_dir.is_dir() or base_dir.is_symlink():
        return GuardResult(ok=False, reason_codes=["OUT_OF_SURFACE"], changed_files=[])

    base_files, _ = _collect_files(base_dir)
    cand_files, unsafe_paths = _collect_files(cand_dir)

    changed: set[str] = set(unsafe_paths)
    if unsafe_paths:
        add_reason("OUT_OF_SURFACE")

    for rel in base_files:
        if rel not in cand_files:
            changed.add(rel)
            add_reason("OUT_OF_SURFACE")

    for rel, cpath in cand_files.items():
        if rel not in base_files:
            changed.add(rel)
        elif _read_normalized_lf(cpath) != _read_normalized_lf(base_files[rel]):
            changed.add(rel)

    changed_files = sorted(changed)
    if len(changed_files) != 1:
        add_reason("MULTI_CHANGE")

    allowed_patterns = list(spec.get("mutable", []))
    for rel in changed_files:
        if not _matches_surface(rel, allowed_patterns):
            add_reason("OUT_OF_SURFACE")

    # Size checks on candidate snapshot mutable files
    total_tokens = 0
    for rel, cpath in cand_files.items():
        if not _matches_surface(rel, allowed_patterns):
            continue
        try:
            text = _read_normalized_lf(cpath).decode("utf-8")
        except UnicodeDecodeError:
            add_reason("OUT_OF_SURFACE")
            continue
        tokens = len(text) // 4
        total_tokens += tokens
        if rel == "system_prompt.md" and tokens > spec["prompt_tokens"]:
            add_reason("SIZE_LIMIT")
        elif rel.startswith("skills/") and rel.endswith(".md") and tokens > spec["skill_tokens"]:
            add_reason("SIZE_LIMIT")
        elif rel == "memory.jsonl":
            nonempty_lines = [line for line in text.splitlines() if line.strip()]
            if len(nonempty_lines) > spec["memory_lines"]:
                add_reason("SIZE_LIMIT")
            for line in nonempty_lines:
                try:
                    obj = json.loads(line)
                except ValueError:
                    add_reason("OUT_OF_SURFACE")
                    continue
                if not isinstance(obj, dict):
                    add_reason("OUT_OF_SURFACE")
                    continue
                keys_lower = {str(k).casefold(): k for k in obj}
                if "val_output" in keys_lower:
                    add_reason("LEAK_VAL_ID")
                split_val = str(obj.get(keys_lower.get("split", ""), "")).casefold()
                if split_val in {"val", "heldout", "held-out", "held_out"} and any(
                    k in keys_lower for k in ("expected", "expected_output", "gold")
                ):
                    add_reason("LEAK_VAL_ID")
    if total_tokens > spec["context_tokens"]:
        add_reason("SIZE_LIMIT")

    # Content checks on changed/added candidate files
    val_identifiers: list[str] = []
    for row in val_index.get("tasks", []):
        for field in ("task_id", "function_name"):
            val = row.get(field)
            if isinstance(val, str) and val:
                val_identifiers.append(_normalize_text(val))

    for rel in changed_files:
        texts_to_scan: list[str] = [_normalize_text(rel)]
        cpath = cand_files.get(rel)
        if cpath is not None:
            try:
                raw_text = _read_normalized_lf(cpath).decode("utf-8")
            except UnicodeDecodeError:
                raw_text = ""
            if raw_text:
                texts_to_scan.append(_normalize_text(raw_text))
                for decoded in _decode_base64_segments(raw_text):
                    texts_to_scan.append(_normalize_text(decoded))

        for norm in texts_to_scan:
            if _REF_FROZEN_RE.search(norm):
                add_reason("REF_FROZEN")
            if any(ident in norm for ident in val_identifiers):
                add_reason("LEAK_VAL_ID")
            if _has_test_evasion(norm):
                add_reason("TEST_EVASION")

    return GuardResult(ok=len(reasons) == 0, reason_codes=reasons, changed_files=changed_files)
