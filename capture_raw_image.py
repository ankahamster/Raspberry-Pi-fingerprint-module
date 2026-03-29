import RPi.GPIO as GPIO
import serial
import time

WAK_PIN = 17
SERIAL_PORT = "/dev/serial0"
BAUDRATE = 57600

# 许多指纹模块的原始图像常见是 256x288，4-bit灰度
IMG_WIDTH = 256
IMG_HEIGHT = 288

GPIO.setmode(GPIO.BCM)
GPIO.setup(WAK_PIN, GPIO.IN)

ser = serial.Serial(SERIAL_PORT, BAUDRATE, timeout=2)

def send_cmd(cmd: bytes):
    ser.reset_input_buffer()
    ser.write(cmd)

def read_exact(n: int, timeout=5):
    data = b""
    start = time.time()
    while len(data) < n:
        chunk = ser.read(n - len(data))
        if chunk:
            data += chunk
        if time.time() - start > timeout:
            break
    return data

def get_image():
    cmd = bytes([
        0xEF, 0x01,
        0xFF, 0xFF, 0xFF, 0xFF,
        0x01,
        0x00, 0x03,
        0x01,        # GetImage
        0x00, 0x05
    ])
    send_cmd(cmd)
    resp = read_exact(12, timeout=2)
    return resp

def up_image_start():
    cmd = bytes([
        0xEF, 0x01,
        0xFF, 0xFF, 0xFF, 0xFF,
        0x01,
        0x00, 0x03,
        0x0A,        # UpImage
        0x00, 0x0E
    ])
    send_cmd(cmd)
    resp = read_exact(12, timeout=2)
    return resp

def parse_ack(resp: bytes):
    if len(resp) != 12:
        return False, f"ACK长度不对: {resp}"

    if resp[0] != 0xEF or resp[1] != 0x01:
        return False, f"包头错误: {resp}"

    if resp[6] != 0x07:
        return False, f"不是ACK包: {resp}"

    confirm_code = resp[9]
    if confirm_code == 0x00:
        return True, "成功"
    return False, f"错误码: 0x{confirm_code:02X}"

def read_image_packets():
    """
    读取模块持续发送的数据包。
    常见包结构：
    Header(6字节) + PID(1字节) + Length(2字节) + Payload + Checksum(2字节)

    PID:
      0x02 = data packet
      0x08 = end packet
    """
    raw_payload = bytearray()

    while True:
        header = read_exact(9, timeout=3)
        if len(header) < 9:
            raise RuntimeError(f"读包头失败: {header}")

        if header[0] != 0xEF or header[1] != 0x01:
            raise RuntimeError(f"图像包包头错误: {header}")

        pid = header[6]
        packet_len = (header[7] << 8) | header[8]

        # packet_len = payload + checksum(2字节)
        body = read_exact(packet_len, timeout=3)
        if len(body) < packet_len:
            raise RuntimeError(f"图像包体读取不完整: len={len(body)}, expected={packet_len}")

        payload = body[:-2]
        raw_payload.extend(payload)

        if pid == 0x08:
            break
        elif pid != 0x02:
            raise RuntimeError(f"未知PID: 0x{pid:02X}")

    return bytes(raw_payload)

def raw4bit_to_pgm(raw_bytes: bytes, width: int, height: int, filename: str):
    """
    很多指纹模块上传图像是4-bit灰度：
    一个字节 = 两个像素
    高4位一个像素，低4位一个像素
    """
    pixels = bytearray()

    for b in raw_bytes:
        hi = (b >> 4) & 0x0F
        lo = b & 0x0F
        pixels.append(hi * 17)  # 0-15 映射到 0-255
        pixels.append(lo * 17)

    expected_pixels = width * height
    if len(pixels) < expected_pixels:
        raise RuntimeError(f"像素数据不足: {len(pixels)} < {expected_pixels}")

    pixels = pixels[:expected_pixels]

    with open(filename, "wb") as f:
        header = f"P5\n{width} {height}\n255\n".encode()
        f.write(header)
        f.write(pixels)

def wait_touch_and_capture():
    print("系统启动，等待触摸...")

    while True:
        if GPIO.input(WAK_PIN) == 1:
            print("检测到触摸，开始采图...")

            resp = get_image()
            print("GetImage 返回:", resp)
            ok, msg = parse_ack(resp)
            print("GetImage 结果:", msg)

            if not ok:
                time.sleep(2)
                continue

            print("开始上传原始图像...")
            resp = up_image_start()
            print("UpImage ACK:", resp)
            ok, msg = parse_ack(resp)
            print("UpImage 结果:", msg)

            if not ok:
                print("模块可能不支持上传原始图像，或当前图像缓冲区不可上传。")
                time.sleep(2)
                continue

            try:
                raw = read_image_packets()
                print(f"收到原始图像数据 {len(raw)} 字节")

                ts = time.strftime("%Y%m%d_%H%M%S")
                raw_filename = f"finger_raw_{ts}.bin"
                pgm_filename = f"finger_{ts}.pgm"

                with open(raw_filename, "wb") as f:
                    f.write(raw)

                raw4bit_to_pgm(raw, IMG_WIDTH, IMG_HEIGHT, pgm_filename)
                print(f"已保存原始数据: {raw_filename}")
                print(f"已保存灰度图像: {pgm_filename}")
                print("你可以在树莓派上直接查看 .pgm 文件，或拷到电脑上看。")

            except Exception as e:
                print("上传图像失败:", e)

            time.sleep(3)

        time.sleep(0.1)

try:
    wait_touch_and_capture()
except KeyboardInterrupt:
    print("程序结束")
finally:
    GPIO.cleanup()
    ser.close()
