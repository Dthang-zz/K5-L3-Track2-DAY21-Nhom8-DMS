# Báo cáo QC Day 21 · DMS (`day21-g01`)

## 1. Phạm vi và dữ liệu
- **Gói đề**: `day21-g01` (`driver_id = drv-g01`), 3 clip tổng hợp 16 s, CFR 30 fps (`g01-c1` fatigue, `g01-c2` distraction, `g01-c3` occlusion), tổng 1 440 frame. Có 1 432 frame thấy mặt; `g01-c2` frame 118..125 đặt `outside`.
- **Landmark**: 12 ảnh, 600 điểm: 9 ảnh tổng hợp (3/clip) và 3 ảnh LaPa (`g01-c1r` mặt nghiêng, `g01-c2r` kính râm, `g01-c3r` há miệng).
- **Overlap**: `g01-c1-r2` gồm video 480 frame (task 65) và 3 ảnh tổng hợp của c1 (150 điểm, task 66).
- **Dữ liệu cá nhân**: 14 ZIP chỉ chứa `annotations.xml`. Đã xoá `<username>` và `<email>` trước khi chạy `normalize`/`check`/`compare`. Không commit ảnh, video hay gói đề.

## 2. Số liệu trước và sau khi sửa

| Chỉ số | Before (`qc/before`) | After (`qc/after`) |
|---|---:|---:|
| Flag `check` (blocker / error / review) | 47 (0 / 4 / 43) | 4 (0 / 0 / 4) |
| `UNKNOWN_NO_REASON` | 36 | 0 |
| Frame có ≥ 1 trường `unknown` | 1 434 / 1 434 | 115 / 1 432 (đều có `review_reason`) |
| Điểm landmark có trong export | 580 / 600 | 600 / 600 |
| Event (confirmed / pending) | 1 / 1 + 1 lỗi phone | 3 / 1 |

Đối chiếu lượt `before` với nhãn đã phân xử (`compare --ref work/after --pred work/before` → `qc/before_vs_adjudicated.json`):

| Tầng (mẫu số riêng) | Before | After |
|---|---:|---:|
| `A_state_frames` (n = 1 432 frame thấy mặt) | 1 432 (100 %): `gaze` chưa gán ở mọi frame | 0 (0 %) |
| `A_landmark_points` (n = 600 điểm) | 90 (15,0 %): 20 thiếu, 54 sai trạng thái, 18 lệch vị trí | 0 (0 %) |
| `B_events` (n = 4 đơn vị) | 4 (100 %): thiếu 2 `eyes_closed`, 1 `phone` sai, `yawn` lệch 9 f | 0 (0 %) |
| **Quyết định `dms_lab qc`** | **Rework (batch)** | **Release** |

Lý do: lượt before có cả 3 tầng > 10 % nên Rework toàn lô. Lượt after có mọi tầng ≤ 5 %, đã review xong 63 dòng trong `review_log.csv` và đã phân xử reference, nên Release.

## 3. Ca khó và cách xử lý (xác định ranh giới bằng kiểm tra từng frame)

| Clip / ảnh | Ca khó | Nhãn sau phân xử |
|---|---|---|
| c1 18..33, 278..293 | Nhắm mắt đúng **16 f** (half 16-17 / 34-35, 277 / 294-296) | `eye=closed`, `eyes_closed_event` true tại 18 và 278, false tại 34 và 294. Lượt before gán 20..34 (15 f) và 285..294 (10 f) nên **mất 2 event** |
| c1 331..359 | Ngáp **29 f** (< 30) | `mouth=yawn`, `yawn_event=false` (trước đó là `other_open` và `unknown`) |
| c1 140..147 | Nháy một mắt | `eye_left=closed`, `eye_right=open` → `eye=unknown` + `asymmetric` |
| c1 468..479 | Nhắm mắt chạm biên cuối clip (12 f) | event true + `partial_event` → `pending` |
| c2 20..30 | Cầm điện thoại nhưng mắt vẫn nhìn đường | `gaze=road`: ca âm khó, không gán `phone` |
| c2 267..295 | Cúi nhìn điện thoại **29 f** | `head=down`, `gaze=phone`, `phone_event=false` |
| c2 55..79 / 162..180 / 211..228 | Cúi nhìn đùi / quay phải | `down`+`other` / `right`+`mirror` |
| c2 118..125 | Mặt rời khung hình | track `outside` (không kéo nhãn qua) |
| c3 15..29 | Nhắm **15 f** | `closed`, event false (bẫy 15/16) |
| c3 70..99, 349..381 | Khẩu trang | `mouth=occluded`, `yawn_event=unknown`, `review_reason=occlusion` |
| c3 164..177 / 217..246 | Tay che mắt trái / kính râm | mắt `occluded`, `eyes_closed_event=unknown` + `occlusion` |
| c3 282..311 | Ngáp **30 f** | event true tại 282, false tại 312 (trước đó 291..320, lệch 9 f) |
| `c3_f00095` | Khẩu trang | `moingoai`/`moitrong` chuyển `outside` + `mask`; mũi 12–13 `occluded` (ước lượng dưới mép khẩu trang) |
| `c3_f00217` | Kính râm | `mattrai`/`matphai` chuyển `outside` + `sunglasses` |
| `c3_f00170` | Tay che mắt trái | `occluded`, lý do đổi `glasses` → `hand` |
| `c2_f00179` | Quay đầu | 20 điểm môi đặt lại theo viền môi (trước đó lệch trái khoảng 10–15 px) |
| `c1r` / `c2r` (LaPa) | Mặt nghiêng / kính râm | môi `c1r` nhìn thấy nên đổi sang `visible`; mắt `c2r` `occluded` + `sunglasses` (vị trí ước lượng) |

4 flag `review` còn lại đều được đánh dấu `false_positive` trong `review_log.csv`: 1 event `pending` cuối clip c1 và 3 `VISIBILITY_MIN` trên cụm mắt bị che có ghi lý do.

## 4. Đồng thuận overlap và phân xử (`qc/agreement.json`, ref = after đã phân xử)

| | Trước phân xử (bản v1) | Sau phân xử |
|---|---|---|
| Event c1 | TP 0 · FP 2 · F1 0,0 | **TP 2 · FP 0 · FN 0 · F1 1,0** (2 vi phạm biên: r2 kết thúc muộn 6 f) |
| `eye` | 88,3 %, κ 0,61 | 94,1 %, κ 0,80 |
| `mouth` | 47,5 %, κ 0,17 | 96,3 %, κ 0,83 |
| Landmark (150 điểm) | 143/150 ≤ 5 px, NME 0,0093 | không đổi |

Cách phân xử: với mỗi bất đồng giữa A và r2, mở đúng frame biên rồi đếm từng frame (mi trên và mi dưới trùng nhau = closed; khe hở = half; miệng mở / khép). Kết quả là r2 **đúng** về sự tồn tại của 2 event `eyes_closed` mà bản A bỏ sót; A đúng hơn ở điểm kết thúc. `frame_error_rate` vẫn bằng 1,0 vì bản r2 (giữ nguyên để bảo toàn tính độc lập) để `gaze`/`phone_event` là `unknown`: đây là lỗi của bản r2, không phải của reference.

## 5. Hạn chế
1. **Làm cá nhân**: một người làm cả A và r2 nên overlap không độc lập thật sự. Đồng thuận đo được có thể lạc quan hơn thực tế.
2. **Phân xử bằng đo pixel trên video tổng hợp**: ranh giới được xác định bằng script đo độ mở mắt/miệng và độ dịch khuôn mặt (coding agent hỗ trợ), sau đó nhãn được ghi vào CVAT qua REST API (`PUT /api/tasks/{id}/annotations`) và export lại bằng `dms_lab export`. Cách này chỉ đáng tin trên ảnh hoạt hình; với video thật vẫn phải duyệt bằng mắt.
3. **Lớp `gaze` có tính quy ước**: quay đầu sang phải được gán `mirror` (theo ví dụ demo), có thể bị chấm là `side`. Khi đeo kính râm, `gaze` giữ `road` vì đầu nhìn thẳng.
4. **Vị trí landmark**: còn 7/150 điểm ở c1 lệch > 5 px giữa A và r2 chưa phân xử từng điểm. Đầu lông mày ở `c2_f00274` lệch khoảng 7–9 px so với đầu nét vẽ. Trên ảnh LaPa, vị trí mắt sau kính râm chỉ là ước lượng.
5. `check` không đo accuracy so với gold (`accuracy: not_evaluated`). Lượt before chỉ có 4 error nhưng thực tế sai 100 % frame state, nên cần review thủ công chứ không chỉ dựa vào số flag.
