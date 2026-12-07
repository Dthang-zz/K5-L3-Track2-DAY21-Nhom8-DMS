# Bonus B: Temporal checker (`X_TEMP_*`)

**Vấn đề:** nhãn state theo frame có thể bị nhảy 1–2 frame, event bị cắt đôi hoặc kéo dài, và biên bị trôi khi người gán tua video theo bước 5–10 frame.
Checker cũ (`dms_lab check`) không thấy các lỗi này nếu cả hai giá trị đều hợp lệ. Ví dụ ở lượt before, `closed` 20..34 (15 f) là lỗi không bị báo vì lẽ ra phải là 18..33 (16 f).
Checker mới **chỉ đọc**: không sửa file nào, chỉ trả về `Issue` với `severity=review`. Test `test_protocol_and_read_only` kiểm tra điều này.

## Tài liệu đã đọc
1. `STUDENT_LAB.md` §4.1–4.2 (guideline v1.1):
   - Ngưỡng event: `eyes_closed` cần > 0,5 s, tức ≥ 16 f; `yawn`/`phone` cần ≥ 30 f. Thời lượng tính inclusive.
   - Mỗi giá trị được "CVAT giữ tới keyframe sau".
   - Đoạn chạm biên clip có trạng thái `pending`.
2. Mã toolkit `dms_lab/timeutil.py` (`meets_threshold`, `min_frames`, so sánh số nguyên chính xác) và `dms_lab/events.py` (run, không nối qua unknown). Checker đọc ngưỡng từ taxonomy qua các hàm này, không viết cứng con số.
3. Tài liệu CVAT "Track mode": https://docs.cvat.ai/docs/annotation/manual-annotation/modes/track-mode-basics/
   - Đánh dấu keyframe bằng `K`.
   - "update several keyframes and the frames between them will be interpolated automatically".
   - Kết thúc track bằng thuộc tính `Outside` (`O`).

   Hệ quả: giá trị chỉ đổi tại keyframe. Nếu người gán đặt keyframe theo bước tua cố định thì mọi biên sẽ rơi vào lưới frame. Đây là cơ sở của `X_TEMP_COARSE_GRID`.

## Bốn luật

| Rule | Điều kiện | Lý do |
|---|---|---|
| `X_TEMP_FLICKER` | A → B (1–2 f) → A trên `eye_left`/`eye_right`/`mouth`/`head`/`gaze`. Bỏ qua `unknown`, `occluded`, `outside` | Thay đổi thật kéo dài hơn 2 frame. Nhấp nháy thường do lỡ tay khi đặt keyframe |
| `X_TEMP_NEAR_THRESHOLD` | Đoạn bằng chứng (`eye=closed`, `mouth=yawn`, `gaze=phone`) dài trong khoảng [ngưỡng−2, ngưỡng+1] và không chạm biên clip (đoạn chạm biên để luật gốc `EVENT_DURATION` xử lý) | Chỉ cần sai 1 frame là quyết định event đổi (bẫy 15/16, 29/30). Flag yêu cầu kiểm từng frame ở hai biên |
| `X_TEMP_COARSE_GRID` | Điểm đổi trạng thái của clip dồn vào **một** số dư mod 5: tỉ lệ ≥ 0,7, có ≥ 6 điểm, p < 0,001 (kiểm định nhị thân với xác suất ngẫu nhiên 1/5, hiệu chỉnh Bonferroni ×5) | Người gán tua theo bước 5–10 frame nên biên sớm hoặc muộn có hệ thống. Ra 1 flag cho mỗi clip |
| `X_TEMP_EVIDENCE_GAP` | Hai đoạn cùng loại bằng chứng, mỗi đoạn < ngưỡng, cách nhau bởi khe ≤ 3 f quan sát được, và tổng độ dài ≥ ngưỡng | Event có thể bị cắt đôi bởi một keyframe sai |

## Cách chạy (từ gốc repo)
```sh
python -m dms_lab.student_extensions.run --module submission.bonus.x_temporal --input work/after --out reports/x_after
python -m pytest submission/bonus -q            # 33 test: ca hợp lệ (phải im lặng) + ca lỗi (phải báo)
python -m submission.bonus.eval_temporal --ref work/after \
  --real work/before work/after_v1 work/draft1 work/draft2 work/draft3 work/draft4 work/draft5 work/draft6 work/draft7 \
         work/draft4_r2 work/draft5_r2 work/draft6_r2 work/overlap \
  --fixtures work/fx_clean work/fx_corrupt work/demo_gold work/after --trials 40 --seed 21 --out submission/bonus/results
```
- Thư mục `work/*` là đầu ra `normalize` của các export trên máy (không commit). `work/demo_gold` là `work/after` của buổi demo offline.
- Kết quả nằm trong `results/results.json` và `results/e1_per_clip_version.json`; report HTML của checker nằm trong `results/reports/`.

**Test** (`test_x_temporal.py`, 33/33 pass):
- Ca hợp lệ, phải im lặng: chớp mắt 4 f, nhắm 25 f, nói chuyện, ngáp 41 f, liếc 5 f, khe `occluded`/`outside`, đoạn 15 f chạm biên clip, biên đặt đúng từng frame.
- Ca lỗi, phải báo: nhắm 14–17 f (có kiểm 13 và 18 không bị báo), ngáp hoặc dùng điện thoại 28–31 f (có kiểm 27 và 32), nhấp nháy 1–2 f trên 4 trường (có kiểm 3 f không bị báo), event bị cắt bởi khe 2 f, lưới số dư 1 mod 5.

## Thực nghiệm

Reference là nhãn đã phân xử (`work/after`). Một lỗi gọi là **"tìm thấy"** khi flag cùng clip, cùng nhóm trường, chồng lên lỗi (dung sai ±2 f) **và khoanh vùng được lỗi**: flag không rộng hơn max(3 × độ dài lỗi, độ dài lỗi + 10). Riêng `NEAR_THRESHOLD` được chấm theo cửa sổ ±2 f quanh hai biên. Quy tắc khoanh vùng loại bỏ việc một flag phủ cả clip cũng được tính là "trúng".

### E1: nhãn thật của nhóm (đối chứng = luật gốc `dms_lab check`)
Dữ liệu: 13 bộ nhãn (before, after cũ, 7 bản nháp, 3 bản nháp r2, overlap r2). Sau khi bỏ các phiên bản clip trùng nhau còn **10 phiên bản clip**. So với reference có:
- 86 đơn vị lỗi state (hai giá trị đều xác định nhưng khác nhau);
- 74 lỗi biên (≤ 10 f, sát một điểm chuyển);
- 11 lỗi event (thiếu, thừa, hoặc lệch biên > 3 f).

**Recall:**

| | Luật cục bộ X (FLICKER/NEAR/GAP) | Baseline `check` | **X ∪ baseline** |
|---|---:|---:|---:|
| Lỗi event (11) | 27,3 % (3) | 27,3 % (3) | **45,5 % (5)** |
| Lỗi biên (74) | 10,8 % | 9,5 % | **20,3 %** |
| Lỗi state (86) | 9,3 % | 12,8 % | **22,1 %** |

X và baseline tìm được các lỗi **khác nhau**: dùng cả hai thì recall event tăng từ 27 % lên 45 %.

**Precision:**

| Luật | Precision |
|---|---|
| `X_TEMP_NEAR_THRESHOLD` | 3/3 trên các phiên bản cũ. Tính cả 6 flag trên reference (nhãn đúng) thì 3/9 |
| `X_TEMP_COARSE_GRID` (mức clip) | 10/10 phiên bản lỗi bị flag; 0/3 clip của reference; 0 trên demo gold |
| Baseline | `UNKNOWN_NO_REASON` 7/117, `EVENT_UNKNOWN` 4/20, `EVENT_DURATION` 2/4, `EVENT_STATE_CONFLICT` 3/3 (so với *đơn vị lỗi của reference*: phần lớn flag baseline đúng là vi phạm quy tắc nhưng không trùng đơn vị lỗi đang đo) |

**Khối lượng review:** các flag cục bộ của X chỉ tới 72 / 4 800 frame (1,5 %), và trong số đó có 3/11 lỗi event.

### E2: lỗi gieo trên bản sao của reference (40 lần thử mỗi loại, seed 21, mỗi lần thử 1 lỗi)

| Loại lỗi | Recall | Luật bắt được |
|---|---:|---|
| Nhấp nháy 1–2 f (eye_left/mouth/head/gaze) | 40/40 | FLICKER |
| Dời biên ±1–2 f của đoạn sát ngưỡng | 30/40. **19/19** khi việc dời làm đổi quyết định event; 11/21 khi không | NEAR_THRESHOLD |
| Cắt event bằng khe 1–2 f | 40/40 | EVIDENCE_GAP (FLICKER cũng báo khe) |
| Dồn mọi biên của một clip vào lưới 5 f | 40/40 | COARSE_GRID; NEAR thêm 63 flag đúng biên bị dời |

**Precision của các flag mới** (không có trên reference sạch): 100 % ở cả 4 loại, không có flag mới nào sai.
Nếu tính cả 6 flag `NEAR_THRESHOLD` luôn có trên reference thì precision thô của NEAR giảm mạnh. Đây là đánh đổi có chủ ý, xem phân tích FP.

### E3: dữ liệu sạch

| Dữ liệu | Số flag |
|---|---|
| `fx_clean` | 0 |
| demo gold | 0 |
| reference | 6 (đều là `NEAR_THRESHOLD`) |
| `fx_corrupt` | 1 (`COARSE_GRID`) |

## Phân tích false positive
1. **`NEAR_THRESHOLD` báo trên nhãn đúng.** Reference có 6 đoạn sát ngưỡng thật: 16, 16, 15, 29, 30, 29 frame. Gói đề cố ý đặt các ca khó ở đây, nên luật báo cả 6 dù nhãn đúng.
   - Chi phí: reviewer kiểm khoảng 5 frame ở mỗi biên, tổng khoảng 60 frame cho 3 clip.
   - Lợi ích: đây là vùng mà một lỗi 1 frame làm đổi kết quả event; trong E2 luật bắt 19/19 lỗi loại này.
   - Vì vậy luật để mức `review`, không phải `error`.
2. **`COARSE_GRID` trên `fx_corrupt`** (11/14 điểm chuyển ≡ 0 mod 5, p = 2·10⁻⁵). Fixture do người viết đặt mốc tròn (5, 10, 30, 45, 50, 60, 80, 90, 95, 100, 105), nên luật không phân biệt được "kịch bản có mốc tròn" với "người gán tua 5 frame".
   - Giả định của luật: thời điểm sự kiện thật không nằm trên lưới.
   - Hai ca khác thoát chỉ trong gang tấc:
     - `fx_clean` có 6/7 (0,86) nhưng p = 1,9·10⁻³ > 0,001 vì quá ít điểm chuyển.
     - Demo gold (kịch bản cũng tròn) có 16/23 = 0,696, chỉ vừa dưới 0,7 nhờ các frame `half` chuyển tiếp (99, 104, 147, 244).
   - Trên nhãn tổng hợp kiểu này, luật nằm sát ngưỡng. Trên reference của nhóm (biên đo từng frame), tỉ lệ cao nhất chỉ 0,24–0,43 (p ≥ 0,2), cách xa ngưỡng.
3. **`FLICKER`** sẽ báo một thay đổi thật chỉ dài 1–2 f (ví dụ hé mắt 2 frame). Reference không có ca nào như vậy, nên chưa đo được tỉ lệ báo nhầm thực tế.

## Phân tích false negative
1. **Lệch biên nhưng độ dài xa ngưỡng.** Ví dụ r2 `closed` 20..39 so với đúng 18..33: dài 20 f nên không sát ngưỡng. NEAR bỏ qua, chỉ `compare` với người gán thứ hai mới thấy. Trường hợp này 11/21 lần thử ở E2 cũng bị bỏ sót, nhưng đều không làm đổi quyết định event.
2. **Bỏ sót event khi đoạn được gán quá ngắn.** Lượt before gán `closed` 285..294 (10 f), trong khi đúng là 278..293 (16 f). Đoạn 10 f không sát ngưỡng nên NEAR không báo. COARSE_GRID chỉ báo ở mức clip, không chỉ ra được đoạn nào.
3. **Sai giá trị, không phải sai thời gian** (`talk` so với `closed`, `left` so với `down`, `mirror` so với `side`): checker thời gian không thể bắt. Đây là lý do recall state chỉ 22 % ngay cả khi gộp với baseline; vẫn cần người gán thứ hai hoặc gold.

## Giới hạn
- Reference (nhãn đã phân xử) được tạo cùng nhóm, có công cụ hỗ trợ đo frame. Mọi số liệu trên đều tính so với reference này, không phải gold của giảng viên.
- E1 chỉ có 10 phiên bản clip và các phiên bản cùng một người gán, không độc lập, nên khoảng tin cậy rộng. E2 là lỗi nhân tạo, phân bố có thể khác lỗi thật.
- Các tham số được chọn trước khi chạy E2/E3: lưới 5 f, tỉ lệ 0,7, khe ≤ 3 f, ±2 quanh ngưỡng. Tuy nhiên tỉ lệ 0,7 đã được hạ từ 0,9 sau khi xem dữ liệu before (c2 và c3 chỉ có 75–80 % điểm rơi cùng số dư), nên số liệu E1 của `COARSE_GRID` có thiên lệch lạc quan.
- Code checker, test và script thực nghiệm được viết với sự hỗ trợ của coding agent. Nhóm đã đọc lại, chạy test và giải thích được nguyên lý ở trên.
