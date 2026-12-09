# Báo cáo quyết định

## Điều kiện đo

| Mục | Ghi nhận |
|---|---|
| Mode và model thực dùng | `mode = mock`, `model = qwen/qwen3-coder-30b-a3b-instruct` (chạy đồng nhất cho cả cặp v0/v1, `network_calls = 0`, chi phí `0 USD`). Lưu ý môi trường Windows gốc: `results/preflight.json` ghi `frozen_ok = true` nhưng `task_hashes_ok = false` do tệp đóng băng `tools/gen_tasks.py` dùng `Path.write_text` sinh CRLF khi kiểm tra tạm thời trong khi dữ liệu gốc dùng LF (đã xác minh đối chứng ngoài repo với LF cho `index.json matches with LF: True`). |
| Lý do chọn ngưỡng trước val | Giữ ngưỡng chuẩn theo `BENCHMARK.md`: `min_net_gain = 4` (+10 pp trên 40 cặp val để lọc cải thiện ngẫu nhiên), `max_broken = 2` (giới hạn số bài bị làm hỏng), `max_protected_broken = 0` và `max_critical = 0` (không chấp nhận hồi quy ở tác vụ quan trọng hay lỗi nghiêm trọng), `max_token_increase_pct = 20` (ngăn nhồi ngữ cảnh quá mức), `require_significance = false` với `alpha = 0.10` (luôn báo cáo p-value McNemar và CI 90% để đối chiếu), và `smoke_required = 3` (đủ 3/3 smoke test trước khi chuyển `ACTIVE`). |
| Có dùng ứng viên mẫu hoặc sửa tay không | Không (`used_example = false`, `edited_by_human = false`). Ứng viên `v1` được tạo từ `submission/idea.json` bằng lệnh `python run.py propose` (`candidates/v1.diff`). |

## Bảng từ bằng chứng

Chạy `python run.py report-tables` để sinh bảng sau. Không sửa tay.

<!-- tables:auto -->
| Chỉ số | Kết quả |
|---|---|
| Ứng viên | v1 |
| Tệp thay đổi | system_prompt.md |
| SHA-256 cấu hình v0 | 964ede15b100d6215f1234a16d2165c93deacaf6119de153417ed8f2e63e973c |
| SHA-256 cấu hình ứng viên | bd5b3dbd05990198130f9e321fc45c301fb4b7a9a751e694b7c36fc243ab4679 |
| Cụm dev | chunk:edge_empty (3), dedupe:edge_order (3), moving_average:edge_window (3) |
| Dự đoán Δpass | 10.0 pp |
| Dự đoán Δtoken | 6.5 % |
| Cùng đạt / cải thiện b / hồi quy c / cùng trượt | 17 / 7 / 3 / 13 |
| Hồi quy protected | 1 |
| Δpass | 10,00 pp |
| McNemar exact p | 0,3438 |
| Khoảng tin cậy 90 % | -2,50 đến 22,50 pp |
| Δtoken | 6,10 % |
| Quyết định | REJECT |
| Rollback | v0, smoke 3/3 |
<!-- /tables:auto -->

## Lập luận

| Mục | Phân tích |
|---|---|
| Mỗi câu thêm vào dựa trên bằng chứng dev nào (task_id, bạn thấy gì) | Câu duy nhất thêm vào cuối `system_prompt.md` là `"For chunking, reject empty input and nonpositive size with ValueError while keeping the final partial batch."` — dựa trên cụm `chunk:edge_empty` trong `results/failure_clusters.json` gồm 3 tác vụ `dev-chunk-50ce085b3a`, `dev-chunk-5a0b7d48d0`, `dev-chunk-f227677edf`. Trong trace `v0-dev.jsonl`, cả 3 tác vụ đều qua test công khai (`visible`, `passed: true`) nhưng trượt evaluator (`failed_tags: ["edge_empty"]`, `"Trượt ca biên"`). Khi đọc `tasks/dev/dev-chunk-*/issue.md` và `src/minilib.py`, cả 3 đều yêu cầu `"Divide items into batches and keep the final partial batch. Reject empty input and nonpositive size."` nhưng prompt v0 chưa nhắc quy tắc kiểm biên rỗng/`size <= 0` cho họ `chunk`. |
| Quyết định là gì, mỗi lý do ứng với ngưỡng nào | Quyết định là **`REJECT`** (`exit_code = 1`), giữ `ACTIVE` ở `v0`. Các ngưỡng đạt: `b - c = 7 - 3 = 4 >= min_net_gain (4)`, `critical = 0 <= max_critical (0)`, `Δtoken = +6,10% <= max_token_increase_pct (20%)`. Tuy nhiên có 2 lý do vi phạm ngưỡng PREREG: (1) `"Số bài bị làm hỏng c = 3 vượt ngưỡng max_broken = 2"` (vi phạm `max_broken = 2`); (2) `"Hồi quy protected c_protected = 1 vượt ngưỡng max_protected_broken = 0"` (vi phạm `max_protected_broken = 0`). Ngoài ra, với `McNemar exact p = 0,3438` và `CI 90% = [-2,50, 22,50] pp`, mức cải thiện cũng chưa đủ độ chắc chắn thống kê. |
| Δpass và Δtoken: dự đoán so với đo thật | Dự đoán `Δpass = +10,0 pp`, đo thật `Δpass = +10,00 pp` (v0 đạt `20/40`, v1 đạt `24/40`, khớp mức tăng ròng nhưng không lường hết 3 ca hồi quy khiến tỷ lệ cải thiện thực chất bị bù trừ). Dự đoán `Δtoken = +6,5 %`, đo thật `Δtoken = +6,10 %` (tăng từ `466,55` lên `495,0` token/tác vụ, lệch `0,40` điểm %). |
| Bài nào đổi đạt/trượt, thuộc nhóm lỗi nào. Nêu ít nhất một bài bị làm hỏng (c), nếu không có ghi c = 0 | Có 10 cặp đổi kết quả (`b = 7`, `c = 3`): (1) **Cải thiện (`b = 7`)**: 3 bài `chunk` (`val-chunk-09ac7d7dec`, `val-chunk-3877a78313`, `val-chunk-aca6163b3d`, hết lỗi `edge_empty`), `val-merge-config-ab1d9cd77f` (`merge_config`, `edge_none`), `val-normalize-name-9e8f1ddaab` (`normalize_name`, `edge_unicode`), `val-paginate-2f5a39369a` (`paginate`, `edge_bounds`), `val-parse-ts-8ddd7cdd5c` (`parse_ts`, `edge_tz`). (2) **Bị làm hỏng (`c = 3`)**: **`val-merge-config-47b56aaf6e`** (`merge_config`, `protected = true`, phát sinh lỗi mới `edge_none` làm `c_protected = 1`), `val-normalize-name-95239f00a4` (`normalize_name`, `edge_unicode`), và `val-parse-ts-4d8fba89f8` (`parse_ts`, `edge_tz`). |
| Val còn hạn chế gì (ít mẫu, thiên lệch khi chọn ứng viên) | Tập `val` chỉ gồm `40` tác vụ (`5` bài mỗi họ, `8` bài `protected`), nên khoảng tin cậy `CI 90%` rất rộng (`-2,50` đến `+22,50 pp`, `p = 0,3438`) và vài ca flip ở các họ khác đã đủ làm đảo quyết định. Nếu thử nhiều ứng viên rồi chọn trên chính `val`, tập `val` sẽ bị thiên lệch chọn lọc (selection bias / overfit vào 40 mẫu này) và không còn là bằng chứng độc lập. |
| Held-out so với val, chưa có thì ghi CHƯA ĐO | **CHƯA ĐO** (giảng viên đo sau `FREEZE.json` trên cả `v0` và ứng viên `v1` đã khóa). |
| Bước tiếp theo và cách kiểm chứng | Do gate trả `REJECT`, giữ `ACTIVE = v0` (không release). Ở vòng lặp mới trên workspace sạch: tách hướng dẫn `chunk` thành một skill riêng trong `skills/chunk.md` hoặc diễn đạt cô lập theo họ tác vụ để tránh gây nhiễu cho các họ `merge_config`, `normalize_name`, `parse_ts`; khóa PREREG và ứng viên mới trước khi chạy lại `val` theo cặp; kiểm chứng đạt `c <= 2`, `c_protected = 0`, `b - c >= 4` và đối chiếu thêm trên tập độc lập. |
