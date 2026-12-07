# Bài nộp Day 21 · DMS Annotation & Quality Lab (`day21-g01`)

## Phiên bản công cụ & đặc tả

- **Công cụ**: `CVAT 2.82.1, dms_lab 1.1.0, guideline dms-lab-v1.1`
- **Gói đề**: `day21-g01` (`driver_id: drv-g01`, manifest SHA-256 `68483fe04394`)
- **Môi trường**: Python `3.12.10`, FFmpeg `9.1`

## Lệnh chạy lại quy trình (từ gốc repo)

Sau khi giải nén gói đề `day21-g01-package.zip` và cấu hình `.env`:

```powershell
python -m dms_lab prepare --manifest data/manifests/clips.csv --out data/prepared --seed 21
python -m dms_lab preflight --config config/lab.yaml --cvat on

# Tạo task cho cả 3 clip + bản overlap c1-r2
python -m dms_lab create-tasks --clips c1 --apply
python -m dms_lab create-tasks --clips c2 --apply
python -m dms_lab create-tasks --clips c3 --apply
python -m dms_lab create-tasks --clips c1 --replica 2 --apply

# Xuất annotations-only và làm sạch <username>/<email> trong XML trước khi chạy pipeline
python -m dms_lab export --out exports/before
python -m dms_lab export --out exports/after
python -m dms_lab export --replica 2 --out exports/overlap

# Chuẩn hóa, kiểm tra QC và đo đồng thuận từ các ZIP đã làm sạch
python -m dms_lab normalize --input exports/before --out work/before
python -m dms_lab check --input work/before --out reports/before

python -m dms_lab normalize --input exports/after --out work/after
python -m dms_lab check --input work/after --out reports/after

python -m dms_lab normalize --input exports/overlap --out work/overlap
python -m dms_lab compare --ref work/after --pred work/overlap --intersect --out qc/agreement.json

# Đo lỗi của lượt before so với nhãn đã phân xử (mẫu số/lỗi cho qc_input_before.yaml)
python -m dms_lab compare --ref work/after --pred work/before --out qc/before_vs_adjudicated.json

# Sinh mẫu phiếu QC và tính quyết định theo tầng
python -m dms_lab qc --form-template qc/qc_form.csv --manifest data/manifests
python -m dms_lab qc --input qc/qc_input_after.yaml --before qc/qc_input_before.yaml --out qc/qc_summary.json
```

### Đầu vào YAML cho lệnh `qc`

Hai tệp nằm trong `qc/qc_input_before.yaml` và `qc/qc_input_after.yaml`. Số lỗi xác nhận lấy từ `qc/before_vs_adjudicated.json` và `qc/review_log.csv`.

| Tầng | Before (n / lỗi) | After (n / lỗi) |
|---|---|---|
| `A_state_frames` | 1432 / 1432 | 1432 / 0 |
| `A_landmark_points` | 600 / 90 | 600 / 0 |
| `B_events` | 4 / 4 | 4 / 0 |
| Quyết định | **Rework (batch)** | **Release** |

### Sửa nhãn lượt after

Nhãn được sửa trên CVAT (task 59–64) rồi export lại vào `exports/after` bằng `python -m dms_lab export --out exports/after`.
Ranh giới trạng thái được xác định bằng kiểm tra từng frame, có coding agent hỗ trợ đo độ mở mắt/miệng và độ dịch khuôn mặt trên video tổng hợp.
Nhãn được ghi vào CVAT qua REST API của CVAT, xem mục 5 của `report.md`. Bản overlap `-r2` được giữ nguyên.

## Bonus

Bài làm hướng **B: Temporal**, xem `bonus/README.md`. Checker chỉ đọc gồm 4 luật `X_TEMP_*`, 33 test, và thực nghiệm precision/recall trên 3 nhóm dữ liệu: nhãn thật, lỗi gieo, fixture. Đối chứng là `dms_lab check`.

```sh
python -m dms_lab.student_extensions.run --module submission.bonus.x_temporal --input work/after --out reports/x_after
python -m pytest submission/bonus -q
python -m submission.bonus.eval_temporal --ref work/after --real work/before work/after_v1 work/draft* work/overlap --fixtures work/fx_clean work/fx_corrupt --out submission/bonus/results
```

## Đóng góp thành viên

> **Lưu ý**: Bài lab này được thực hiện **cá nhân** (1 người đảm nhận toàn bộ các vai trò từ gán nhãn 3 clip, gán độc lập bản `-r2`, kiểm tra tự động, review/sửa lỗi, lập phiếu QC và viết báo cáo).

| Thành viên | Vai trò                                                         | Đóng góp                                                                                                                                                                                                                                                                                                                                                                       |
| ---------- | --------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Duc Thang  | Cá nhân (Annotator A/B/C/D, Reviewer, Data Engineer/QC, Report) | Chạy setup/preflight, tạo 8 task CVAT (`59..66`), gán nhãn trạng thái/sự kiện 3 clip (`c1, c2, c3`), gán 12 ảnh landmark (9 tổng hợp + 3 LaPa), gán bản overlap `c1-r2`, làm sạch thông tin cá nhân trong ZIP, thực hiện review & sửa lỗi từ `before` sang `after` (có coding agent hỗ trợ đo frame và ghi nhãn qua CVAT API), phân xử bất đồng c1 vs c1-r2, chạy `compare --intersect`, điền `review_log.csv`, `qc_form.csv`, `qc_summary.json` và hoàn thiện báo cáo. |
