import RPi.GPIO as GPIO
import serial
import time

# ===== GPIO设置 =====
WAK_PIN = 17

GPIO.setmode(GPIO.BCM)
GPIO.setup(WAK_PIN, GPIO.IN)

# ===== 串口设置 =====
ser = serial.Serial('/dev/serial0', 57600, timeout=2)

print("系统启动，等待触摸...")

def get_image():
    # AS608 / JM-101 采图命令
    cmd = bytes([
        0xEF, 0x01,
        0xFF, 0xFF, 0xFF, 0xFF,
        0x01,
        0x00, 0x03,
        0x01,        # GetImage
        0x00, 0x05
    ])

    ser.reset_input_buffer()
    ser.write(cmd)
    time.sleep(0.5)

    resp = ser.read(12)   # ACK包通常12字节
    return resp

def parse_get_image_response(resp):
    if len(resp) < 10:
        return False, f"返回数据太短: {resp}"

    # 基本包头检查
    if resp[0] != 0xEF or resp[1] != 0x01:
        return False, f"包头不对: {resp}"

    if resp[6] != 0x07:
        return False, f"不是ACK包: {resp}"

    confirm_code = resp[9]

    if confirm_code == 0x00:
        return True, "采集成功，模块已获得指纹图像"
    elif confirm_code == 0x02:
        return False, "传感器上没有检测到手指"
    elif confirm_code == 0x03:
        return False, "采图失败"
    else:
        return False, f"返回错误码: 0x{confirm_code:02X}"

try:
    while True:
        if GPIO.input(WAK_PIN) == 1:
            print("检测到触摸，开始采集指纹图像...")

            resp = get_image()
            print("模块返回:", resp)

            ok, msg = parse_get_image_response(resp)
            print(msg)

            time.sleep(2)

        time.sleep(0.1)

except KeyboardInterrupt:
    print("程序结束")

finally:
    GPIO.cleanup()
    ser.close()
