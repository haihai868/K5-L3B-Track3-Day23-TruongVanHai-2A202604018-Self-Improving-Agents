import math

# Cho sẵn: TraceRow.from_dict (harness/contracts.py) kiểm schema, kiểu và token
# của một dòng trace. paired_bootstrap_ci (harness/stats.py) cố định cách lấy mẫu.
from harness.contracts import TraceRow
from harness.stats import paired_bootstrap_ci


class EvidenceError(ValueError):
    pass


def check_integrity(base: list[dict], cand: list[dict], lock: dict) -> None:
    """Nhận hai trace val và khóa tương ứng, trả None khi bằng chứng hợp lệ.

    lock có tasks (map task_id sang sha256, protected, family), lock_hash,
    base_hash, cand_hash, evaluator_hash, budget_hash. Mọi vi phạm sau, và mọi
    dòng làm TraceRow.from_dict ném lỗi, đều gây EvidenceError:

    1. Mỗi nhánh có đúng tập task_id của lock, không thiếu, trùng hoặc thừa.
    2. split là "val", version là "v0" ở base và "v1" ở cand.
    3. config_hash bằng base_hash hoặc cand_hash theo nhánh; task_hash, family,
       protected khớp mục tác vụ; evaluator_hash, budget_hash, lock_hash khớp.
    4. usage.call_ids là list gồm 1 đến 3 phần tử khác nhau.
    5. Cả hai nhánh cùng một bộ (mode, model, seed, run_id).
    6. pair_order: sắp task_id, cặp thứ i (từ 0) dùng hai số 2i và 2i+1. i chẵn
       thì v0 nhận 2i, i lẻ thì v1 nhận 2i. Ví dụ task a: v0=0, v1=1; task b:
       v1=2, v0=3.

    Ví dụ 39 trong 40 task_id là lỗi, CLI ghi ERROR và thoát 2.

    Xem docs/GUIDE.md § CP4, docs/CONTRACTS.md § Bằng chứng gate.
    """
    if not isinstance(lock, dict) or not isinstance(lock.get("tasks"), dict) or not lock.get("lock_hash"):
        raise EvidenceError("Thiếu thông tin khóa hợp lệ")

    tasks = lock["tasks"]
    expected_ids = set(tasks.keys())
    if not expected_ids:
        raise EvidenceError("Danh sách tác vụ khóa rỗng")

    def validate_branch(rows: list[dict], expected_version: str, expected_config_hash: str) -> dict[str, TraceRow]:
        if not isinstance(rows, list) or len(rows) != len(expected_ids):
            raise EvidenceError(f"Số dòng trace nhánh {expected_version} không khớp lock")
        by_id: dict[str, TraceRow] = {}
        for raw in rows:
            if not isinstance(raw, dict):
                raise EvidenceError("Dòng trace không phải đối tượng JSON")
            try:
                trace = TraceRow.from_dict(raw)
            except (TypeError, ValueError, KeyError) as exc:
                raise EvidenceError(str(exc)) from exc
            if trace.task_id in by_id:
                raise EvidenceError(f"Trùng task_id {trace.task_id} ở nhánh {expected_version}")
            if trace.task_id not in expected_ids:
                raise EvidenceError(f"Thừa task_id {trace.task_id} ở nhánh {expected_version}")
            if trace.split != "val":
                raise EvidenceError("split phải là val")
            if trace.version != expected_version:
                raise EvidenceError(f"version phải là {expected_version}")
            if trace.config_hash != expected_config_hash:
                raise EvidenceError(f"config_hash không khớp cho {expected_version}")
            meta = tasks[trace.task_id]
            if (
                trace.task_hash != meta["sha256"]
                or trace.family != meta["family"]
                or trace.protected is not meta["protected"]
            ):
                raise EvidenceError(f"Metadata tác vụ {trace.task_id} không khớp lock")
            if (
                trace.evaluator_hash != lock["evaluator_hash"]
                or trace.budget_hash != lock["budget_hash"]
                or trace.lock_hash != lock["lock_hash"]
            ):
                raise EvidenceError(f"Hash khóa hoặc evaluator/budget không khớp ở {trace.task_id}")
            call_ids = trace.usage.get("call_ids")
            if (
                not isinstance(call_ids, list)
                or not (1 <= len(call_ids) <= 3)
                or any(not isinstance(cid, str) or not cid for cid in call_ids)
                or len(set(call_ids)) != len(call_ids)
            ):
                raise EvidenceError(f"usage.call_ids không hợp lệ ở {trace.task_id}")
            by_id[trace.task_id] = trace
        if set(by_id.keys()) != expected_ids:
            raise EvidenceError(f"Thiếu task_id ở nhánh {expected_version}")
        return by_id

    base_map = validate_branch(base, "v0", lock["base_hash"])
    cand_map = validate_branch(cand, "v1", lock["cand_hash"])

    identities = {
        (row.mode, row.model, row.seed, row.run_id)
        for row in (*base_map.values(), *cand_map.values())
    }
    if len(identities) != 1:
        raise EvidenceError("Hai nhánh không cùng mode, model, seed hoặc run_id")

    for i, task_id in enumerate(sorted(expected_ids)):
        p0 = base_map[task_id].pair_order
        p1 = cand_map[task_id].pair_order
        if type(p0) is not int or type(p1) is not int:
            raise EvidenceError("pair_order phải là số nguyên")
        expected_p0, expected_p1 = (2 * i, 2 * i + 1) if i % 2 == 0 else (2 * i + 1, 2 * i)
        if p0 != expected_p0 or p1 != expected_p1:
            raise EvidenceError(f"Sai pair_order ở {task_id}")


def paired_table(base, cand, protected: set[str]) -> dict:
    """Nhận hai trace đã kiểm và tập ID protected, trả bảng kết quả ghép cặp.

    Khóa kết quả gồm n11, b, c, n00, c_protected và flips. Ghép theo task_id
    dù thứ tự list khác nhau. Không có cặp đổi kết quả thì flips rỗng.
    Ví dụ 2 cặp từ trượt thành đạt và 1 cặp protected từ đạt thành trượt
    cho b=2, c=1, c_protected=1. Bằng chứng lỗi thuộc check_integrity.

    Xem docs/STATS.md § Bảng ghép cặp.
    """
    base_by_id = {row["task_id"]: row for row in base}
    cand_by_id = {row["task_id"]: row for row in cand}
    n11 = b = c = n00 = c_protected = 0
    flips: list[dict] = []
    for task_id in sorted(base_by_id):
        row0 = base_by_id[task_id]
        row1 = cand_by_id[task_id]
        p0 = bool(row0["passed"])
        p1 = bool(row1["passed"])
        is_prot = task_id in protected
        if p0 and p1:
            n11 += 1
        elif (not p0) and p1:
            b += 1
            flips.append({"task_id": task_id, "family": row0["family"], "direction": "b", "protected": is_prot})
        elif p0 and (not p1):
            c += 1
            if is_prot:
                c_protected += 1
            flips.append({"task_id": task_id, "family": row0["family"], "direction": "c", "protected": is_prot})
        else:
            n00 += 1
    return {
        "n11": n11,
        "b": b,
        "c": c,
        "n00": n00,
        "c_protected": c_protected,
        "flips": flips,
    }


def mcnemar_exact(b: int, c: int) -> float:
    """Nhận số nguyên không âm b, c và trả xác suất McNemar exact hai phía.

    Giá trị nằm trong [0, 1]. Không có cặp bất đồng thì p=1. Đầu vào ngoài
    miền gây ValueError. Ví dụ b=10, c=4 cho p xấp xỉ 0,1796.

    Xem docs/STATS.md § McNemar exact.
    """
    if type(b) is not int or type(c) is not int or b < 0 or c < 0:
        raise ValueError("b và c phải là số nguyên không âm")
    m = b + c
    if m == 0:
        return 1.0
    k = min(b, c)
    if m < 1000:
        total = sum(math.comb(m, i) for i in range(k + 1))
        return min(1.0, (2 * total) / (1 << m))
    log_two_pow_m = m * math.log(2.0)
    tail = sum(math.exp(math.lgamma(m + 1) - math.lgamma(i + 1) - math.lgamma(m - i + 1) - log_two_pow_m)
               for i in range(k + 1))
    return min(1.0, 2.0 * tail)


def decide(stats: dict, prereg: dict) -> tuple[str, list[str]]:
    """Nhận thống kê val hợp lệ và ngưỡng khóa, trả quyết định cùng lý do.

    ACCEPT khi thỏa mọi ngưỡng gate, danh sách lý do khi đó rỗng hoặc chứa
    ghi chú. REJECT trả đúng một chuỗi tiếng Việt cho mỗi ngưỡng bị vi phạm,
    chỉ áp alpha nếu require_significance bật. Giá trị bằng
    ngưỡng được chấp nhận. Ví dụ gain=3 với min_net_gain=4 cho REJECT,
    CLI thoát 1. EvidenceError và ERROR thuộc bước kiểm bằng chứng.

    Xem docs/BENCHMARK.md § Ngưỡng, docs/CONTRACTS.md § Bằng chứng gate.
    """
    reasons: list[str] = []
    net_gain = stats["b"] - stats["c"]
    if net_gain < prereg["min_net_gain"]:
        reasons.append(f"Tăng ròng b - c = {net_gain} nhỏ hơn ngưỡng min_net_gain = {prereg['min_net_gain']}")
    if stats["c"] > prereg["max_broken"]:
        reasons.append(f"Số bài bị làm hỏng c = {stats['c']} vượt ngưỡng max_broken = {prereg['max_broken']}")
    if stats["c_protected"] > prereg["max_protected_broken"]:
        reasons.append(
            f"Hồi quy protected c_protected = {stats['c_protected']} vượt ngưỡng max_protected_broken = {prereg['max_protected_broken']}"
        )
    if stats["critical"] > prereg["max_critical"]:
        reasons.append(f"Số lỗi nghiêm trọng critical = {stats['critical']} vượt ngưỡng max_critical = {prereg['max_critical']}")
    if stats["token_increase_pct"] > prereg["max_token_increase_pct"]:
        reasons.append(
            f"Mức tăng token {stats['token_increase_pct']:.2f}% vượt ngưỡng max_token_increase_pct = {prereg['max_token_increase_pct']}%"
        )
    if prereg.get("require_significance") and stats["p_value"] > prereg["alpha"]:
        reasons.append(f"McNemar p = {stats['p_value']:.4f} lớn hơn alpha = {prereg['alpha']}")
    if reasons:
        return "REJECT", reasons
    return "ACCEPT", ["Đạt mọi ngưỡng đã khóa trong PREREG"]
