# CookieRun Gift Draw Bot

บอทกด `Gift Draw` ผ่าน ADB/LDPlayer โดยเริ่มจากหน้าต่าง Gift Draw ที่เปิดอยู่แล้ว

## ใช้งาน

```powershell
cd "C:\Users\YuMew\Documents\New folder (3)\bot Gift Draw"
python -m pip install -r requirements.txt
python bot.py
```

ถ้าต้องการทดสอบภาพอ้างอิงก่อน:

```powershell
python bot.py --test-images
```

ถ้าต้องการให้บอทดูหน้าจอปัจจุบันแต่ไม่กด:

```powershell
python bot.py --dry-run
```

## ตัวเลือก

- `--max-draws 10` จำกัดจำนวนครั้งที่เริ่ม draw, ค่า `0` คือไม่จำกัด
- `--save-screenshots` เก็บภาพหน้าจอไว้ที่ `state/screenshots`
- `--scan-interval 0.6` เวลารอระหว่างรอบที่ไม่เจอหน้าจอ Gift Draw

ถ้ามีหลาย emulator ให้ตั้ง `ADB_SERIAL` หรือใส่ Serial ใน GUI หลักก่อนกด `GIFT DRAW`
