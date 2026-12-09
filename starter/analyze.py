from dataclasses import dataclass
import json
from pathlib import Path


class SplitError(ValueError):
    pass


@dataclass
class Cluster:
    key: str
    task_ids: list[str]
    evidence: list[dict]
    hypothesis: str = ""
    split: str = "dev"


def load_dev_trace(path: str) -> list[dict]:
    """Đọc tệp UTF-8 JSONL tại path, trả danh sách object theo thứ tự tệp.

    Bỏ dòng trắng, tệp rỗng cho danh sách rỗng. Một dòng thiếu split hoặc
    có split khác dev làm hỏng cả lượt đọc và gây SplitError. Tệp thiếu gây
    OSError, JSON lỗi gây ValueError. Ví dụ 2 dòng dev và 1 dòng trắng cho 2 row.

    Xem docs/GUIDE.md § CP1, docs/CONTRACTS.md § Tác vụ và trace.
    """
    text = Path(path).read_text(encoding="utf-8")
    rows: list[dict] = []
    for line in text.splitlines():
        if not line.strip():
            continue
        item = json.loads(line)
        if not isinstance(item, dict):
            raise ValueError("Mỗi dòng trace phải là đối tượng JSON")
        if item.get("split") != "dev":
            raise SplitError("Chỉ chấp nhận trace split dev")
        rows.append(item)
    return rows


def cluster_failures(rows: list[dict], min_size: int = 3) -> list[Cluster]:
    """Nhận trace dev và kích thước cụm tối thiểu, trả các Cluster tất định.

    Cụm dùng khóa family:tag đầu tiên, chỉ gồm tác vụ trượt, tính task_id
    duy nhất. Evidence lưu tối thiểu 2 event test_result thật dưới dạng
    {task_id, split, event}. hypothesis ban đầu rỗng. Loại cụm nhỏ hoặc
    thiếu evidence. Từ chối split khác dev bằng SplitError và min_size < 1
    bằng ValueError. Ví dụ 3 tác vụ cùng họ và tag đủ evidence tạo 1 cụm
    với min_size=3, còn 2 tác vụ tạo 0 cụm.

    Xem docs/GUIDE.md § CP1, docs/CONTRACTS.md § Hàm học viên.
    """
    if isinstance(min_size, bool) or not isinstance(min_size, int) or min_size < 1:
        raise ValueError("min_size phải là số nguyên >= 1")
    for row in rows:
        if not isinstance(row, dict) or row.get("split") != "dev":
            raise SplitError("Chỉ chấp nhận trace split dev")

    grouped: dict[str, dict] = {}
    for row in sorted(rows, key=lambda item: str(item.get("task_id", ""))):
        if row.get("passed"):
            continue
        family = row.get("family")
        tags = row.get("failed_tags") or []
        task_id = row.get("task_id")
        if not family or not tags or not isinstance(tags[0], str) or not tags[0] or not task_id:
            continue
        key = f"{family}:{tags[0]}"
        bucket = grouped.setdefault(key, {"task_ids": [], "seen": set(), "evidence": []})
        if task_id in bucket["seen"]:
            continue
        bucket["seen"].add(task_id)
        bucket["task_ids"].append(task_id)
        for event in row.get("events") or []:
            if isinstance(event, dict) and event.get("type", "test_result") == "test_result" and "suite" in event:
                bucket["evidence"].append({"task_id": task_id, "split": "dev", "event": event})

    clusters = [
        Cluster(key=key, task_ids=bucket["task_ids"], evidence=bucket["evidence"], hypothesis="", split="dev")
        for key, bucket in grouped.items()
        if len(bucket["task_ids"]) >= min_size and len(bucket["evidence"]) >= 2
    ]
    clusters.sort(key=lambda item: (-len(item.task_ids), item.key))
    return clusters
