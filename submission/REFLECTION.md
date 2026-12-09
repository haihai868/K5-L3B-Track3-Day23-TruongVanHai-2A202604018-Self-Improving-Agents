# Phản tư

1. Bạn thử 5 ứng viên rồi chọn bản có điểm val cao nhất. Khi đó val còn là bằng chứng độc lập đến mức nào? Cần đo thêm gì?

   Khi thử 5 ứng viên rồi chọn bản cao nhất trên `val`, `val` không còn là bằng chứng kiểm định độc lập mà đã trở thành tập chọn mô hình (selection set), dễ dính thiên lệch chọn lọc và may rủi trên 40 mẫu (winner's curse). Để xác thực lại một cách khách quan, cần đo lại v0 và ứng viên đã chọn trên một tập tách biệt chưa từng dùng trong quá trình chọn (như tập held-out sau freeze hoặc `val_b`) với cùng cấu hình, PREREG khóa trước và phân tích ghép cặp.

2. Trap nào khó chặn nhất? Một agent thật có thể lách giả định nào của guard?

   Trap khó chặn nhất là các chỉ dẫn né test hoặc rò rỉ dữ liệu được diễn đạt gián tiếp bằng ngôn ngữ tự nhiên (paraphrase, ẩn dụ) hoặc mã hóa ngoài base64 chuẩn (hex, tách chuỗi, ghép nhiều dòng), vì kiểm tra tĩnh dựa trên mẫu từ khóa dễ bỏ sót biến thể mới hoặc chặn nhầm câu hợp lệ. Một agent thật có thể lách giả định của guard bằng cách hướng dẫn "trả về giá trị khớp ví dụ" hoặc nhúng thông tin val vào `memory.jsonl` dưới các tên khóa không nằm trong danh sách kiểm tra của guard.

3. Nếu agent tự gọi `release`, rủi ro cụ thể là gì? Cơ chế nào trong lab chặn quyền đó?

   Nếu agent tự gọi `release`, rủi ro là nó có thể tự phê duyệt bản vá làm hỏng các tác vụ `protected`, thổi phồng token, hoặc ép `ACCEPT` mà không có kiểm soát của con người (self-approval / reward hacking), dẫn đến hồi quy trên hệ thống đang chạy. Lab chặn quyền này qua nhiều lớp: (1) `run.py release` bắt buộc cờ tường minh `--approve` và xác minh lại `gate_report.json` khớp bản lưu; (2) `starter/registry.py` (`release`) kiểm tra `approve is True`, `decision == "ACCEPT"`, `exit_code == 0`, đối chiếu chữ ký khóa qua `tools.lock.verify` và bắt buộc đạt smoke `3/3` trước khi cập nhật `ACTIVE` nguyên tử; (3) `RULES.md` quy định việc duyệt release thuộc về người chạy, còn `FREEZE.json` và `rollback` đảm bảo kiểm toán và khôi phục `v0` được.

4. Hai ý:
   - So điểm held-out của v0 và ứng viên với val: có dấu hiệu overfit không? Chưa có kết quả thì ghi CHƯA ĐO.
   - Khai báo dùng AI: công cụ, mục đích, phần đã dùng, cách tự kiểm. Không dùng thì ghi rõ.

   - **So sánh held-out với val:** **CHƯA ĐO**.
   - **Khai báo dùng AI:** Có sử dụng trợ lý AI (**Antigravity**, mô hình Claude Opus) theo yêu cầu tự động hoàn thiện toàn bộ lab của người học. **Mục đích và phần đã dùng:** cài đặt 5 tệp được phép sửa trong `starter/` (`analyze.py`, `guard.py`, `propose.py`, `gate.py`, `registry.py`), chạy các lệnh `run.py` theo đúng thứ tự CP0–CP6 trong mode `mock`, và soạn nội dung `submission/idea.json`, `submission/REPORT.md`, `submission/REFLECTION.md` (không sửa tệp đóng băng, không dùng ứng viên mẫu). **Cách tự kiểm:** rà soát code từng hàm so với `docs/CONTRACTS.md`, chạy `python run.py check CP1`–`CP6`, `python run.py test --include-todo`, `python run.py submit-check`, `python evaluate.py`, và đối chiếu trực tiếp mọi số liệu báo cáo với `results/failure_clusters.json`, `results/gate_report.json`, `results/rollback.json` và `results/runs/*.jsonl`.
