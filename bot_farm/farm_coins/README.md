# CookieRun Farm Bot GUI

PySide6 GUI สำหรับกดฟาร์มผ่าน ADB/LDPlayer โดยสุ่มตำแหน่งคลิกในกรอบหรือวงที่ตั้งไว้

## ติดตั้ง

```powershell
cd "C:\Users\YuMew\Documents\New folder (3)\bot_farm\farm_coins"
python -m pip install -r requirements.txt
```

## เปิด GUI

```powershell
python farm_gui.py
```

## วิธีใช้สั้น ๆ

1. เปิด LDPlayer และเข้า CookieRun
2. เปิด `farm_gui.py`
3. กด `ADB` เพื่อตรวจว่าเชื่อม emulator ได้
4. กด `SCAN` ถ้าต้องการดูว่าหน้าปัจจุบันตรงกับ step ไหน
5. กด `START` เพื่อเริ่มฟาร์ม และกด `STOP` เพื่อหยุด

GUI รุ่นใหม่เป็นหน้า dashboard แบบง่าย มีสถานะบอตและ log อยู่ในหน้าเดียว ไม่มีโหมดซ้อมกดแล้ว เมื่อกด `START` บอตจะกดจริงทันที

ปุ่ม `SEND HEART` จะเรียกบอตเดิมจาก `bot send heart/bot.py` โดยตรง ควรหยุด `AFK FARM` ก่อนใช้งาน เพราะทั้งสองบอตใช้ ADB แตะ emulator เดียวกัน

ปุ่ม `GIFT DRAW` จะเรียกบอตจาก `bot Gift Draw/bot.py` ให้เปิดหน้าต่าง Gift Draw ในเกมไว้ก่อน แล้วกดปุ่มนี้ บอตจะกด Draw, สุ่มเลือกกล่องของขวัญ, และกด Draw again/Confirm ตามหน้าที่เจอ

ค่าเริ่มต้นอ้างอิงจากภาพ 1920x1080 ใน `img_farm_origin` และจะ scale ตามขนาดจอ emulator ให้อัตโนมัติ

ถ้าติ๊ก `Stop when crystal is 3/3` บอตจะเช็กเลข progress ด้านบนเฉพาะตอนอยู่หน้าล็อบบี้/หน้า boost ถ้าอ่านได้ว่า `3/3` จะหยุดบอตและแจ้งเตือนทันที ถ้าไม่ติ๊กจะไม่เช็กค่านี้เลย

หลังจากกด `Multi-Buy` ในรูปที่ 4 บอตจะเข้าสู่โหมดรอสุ่ม และจะไม่กดหน้าจออีกจนกว่าจะเจอหน้า `Boost ready: Play` ในรูปที่ 5 เพื่อไม่ให้ตัวเกมหยุดสุ่มกลางทาง

หลังจากกด `Play` ในรูปที่ 5 บอตจะเข้าสู่โหมดรอวิ่ง และจะไม่กดอะไรระหว่างเกมจนกว่าจะเจอ `Cookie Relay Boost` ในรูปที่ 6 หรือหน้า `Result` ในรูปที่ 7 ถ้ากด Relay Boost แล้วก็จะรอ Result ต่ออย่างเดียว

ช่วงรอวิ่งจะ scan เฉพาะ `Cookie Relay Boost` กับ `Result` เพื่อให้จับปุ่ม Relay ได้ไวขึ้น และ Relay มี soft threshold สำหรับกรณีที่ popup โผล่สั้นหรือภาพขยับ

ช่วงรอ `Cookie Relay Boost` จะใช้ fast scan แบบไม่แตะหน้าจอ เพื่อไม่รบกวนการเล่น

ถ้าเปิด `Fast desktop Relay detection` บอตจะใช้ screenshot จากหน้าจอ Windows เพื่อจับ `Cookie Relay Boost` ให้เร็วกว่า ADB screenshot และจะกดแค่เมื่อเห็นภาพ Relay match จริง ๆ โหมดนี้ต้องให้หน้าต่าง LDPlayer มองเห็นบนจอและไม่ถูกหน้าต่างอื่นบัง

ถ้าเปิด `Fast ADB video Relay detection` บอตจะใช้ ADB H.264 video stream สำหรับจับ `Cookie Relay Boost` ให้เร็วขึ้นโดยไม่ต้องให้ LDPlayer อยู่บนสุด ค่าเริ่มต้นเปิดโหมดนี้ไว้ ส่วน desktop detection ปิดไว้

ถ้าปิด `Use Cookie Relay Boost` บอตจะไม่จับหรือกด `Cookie Relay Boost` ระหว่างวิ่ง และจะรอหน้า `Result` อย่างเดียว เหมาะกับตอนที่ไม่อยากใช้ boost นี้

เมื่อเจอ `Cookie Relay Boost` บอตจะกดแทบจะทันที ไม่ใช้ delay ยาวจาก config เดิมของ step นี้

เพื่อกันบอทไปกด `Fast Start` ตอนต้นเกม ระบบจะยังไม่เปิดการจับ/กด `Cookie Relay Boost` ทันทีหลัง Play แต่จะรอตามค่า `Relay arm delay` ใน GUI ก่อน ค่าเริ่มต้นคือ 25 วินาที

ถ้ามี popup `Congratulations!` / `Run Challenge` แบบรูปที่ 11 โผล่ขึ้นมา บอตจะกด `Confirm` ให้ก่อนแล้วค่อยทำงานต่อ

ถ้าบอทเผลอเปิดหน้าต่างอื่น เช่น `Friend's Info`, `Fortune Bakery`, dialog ส่ง life หรือ `Mailbox` บอตจะตรวจจับ popup เหล่านี้ก่อน step ปกติ แล้วกดปิด/ยกเลิกให้เพื่อกลับมาทำงานต่อ

ถ้าต้องการปรับพื้นที่สุ่มกด ให้เลือก step ในตารางแล้วแก้ส่วน `Selected Click Area`:

- `rect`: สุ่มในกรอบ `x1,y1` ถึง `x2,y2`
- `circle`: สุ่มในวง โดยใช้ `x1,y1` เป็นจุดกลาง และ `x2` เป็น radius

การกดผ่าน ADB จะใช้ `input swipe` ที่จุดเดิมแทน `input tap` เพื่อจำลองการแตะค้างสั้น ๆ โดยสุ่ม hold ประมาณ `45-95ms` ส่วน `Cookie Relay Boost` ใช้ช่วงสั้นกว่า `35-65ms` เพื่อให้ตอบสนองไว

ค่าที่ปรับจะถูกบันทึกไว้ที่ `state/farm_gui_config.json`

## Result log

ค่าเริ่มต้นจะปิด `Save Result snapshots` เพื่อให้หน้า `Result` เบาที่สุด และบอตจะกด `OK` โดยไม่เซฟรูป/CSV/MD

ถ้าเปิด `Save Result snapshots` บอตจะบันทึกข้อมูลก่อนกด `OK`:

- ไฟล์รวม: `state/results.csv`
- ตารางอ่านง่าย: `state/results.md`
- รูปเต็มหน้า Result: `state/results/result-*.png`
- รูป crop เฉพาะ `score`, `mystery_box`, `coins`, `xp`: `state/results/result-*-score.png` ฯลฯ

ถ้าเปิด `OCR Result values` ใน GUI, CSV จะเก็บ `score`, `coins`, `xp` เป็นตัวเลข raw เช่น `13885221` เพื่อเอาไป sort/คำนวณง่าย ส่วน `state/results.md` จะแสดงเลขแบบมี comma อ่านง่ายกว่า

ค่าเริ่มต้นจะปิด `OCR Result values` ด้วย ถ้าเปิด OCR ตอนเจอหน้า Result ครั้งแรกอาจใช้เวลาหลายวินาที แต่รอบถัดไปจะเร็วขึ้นเพราะโมเดลถูกโหลดค้างไว้แล้ว

## Debug log

ถ้า GUI ปิดเองหรือมี error ให้ดูไฟล์นี้:

```text
state/farm_gui.log
```
