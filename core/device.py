import ipaddress
import os
import re
import shlex
import sys
import time
from pathlib import Path
from typing import Optional
import uiautomator2 as u2
import adbutils

# 防止在 Windows 终端/计划任务下打印表情符号时因 GBK 编码报错
if sys.platform == "win32" and hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception as exception:
        print(exception)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
_ENV_LOADED = False


def load_env(env_path: Optional[Path] = None) -> None:
    """
    轻量读取项目根目录 .env 文件并注入环境变量。
    """
    global _ENV_LOADED
    if _ENV_LOADED and env_path is None:
        return

    target = env_path or (PROJECT_ROOT / ".env")
    if target.is_file():
        for raw_line in target.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip()
            if len(val) >= 2 and val[0] == val[-1] and val[0] in ('"', "'"):
                val = val[1:-1]
            if key:
                os.environ.setdefault(key, val)

    if env_path is None:
        _ENV_LOADED = True


def _try_usb_fallback(target_port: int = 5555) -> Optional[str]:
    """
    若无线连接暂时失败，检查是否有已授权的 USB 线连接手机；
    若有，则尝试自动下发 tcpip 端口切换并返回其序列号以便兜底直连。
    """
    try:
        for dev in adbutils.adb.device_list():
            serial = dev.serial
            if ":" in serial or serial.startswith("emulator-"):
                continue
            print(f"🔌 检测到 USB 设备 ({serial})，尝试自动开启 tcpip:{target_port}...")
            try:
                dev.tcpip(target_port)
                time.sleep(2.0)
            except Exception as e:
                print(f"⚠️ USB 开启 tcpip:{target_port} 失败（将尝试直接用 USB 连接）: {e}")
            return serial
    except Exception:
        pass
    return None


def _read_addr_from_ip_file(ip_file: Optional[str], default_port: int = 5555) -> Optional[str]:
    """
    从同步文件（如 OneDrive 同步的 device_ip.txt）读取手机最新无线 ADB 地址。
    文件内容支持纯 IPv4（自动补 :5555）或 IPv4:Port；文件缺失、被占用或内容非法时返回 None。
    """
    if not ip_file:
        return None

    path = Path(ip_file)
    if not path.is_file():
        return None

    try:
        raw = path.read_text(encoding="utf-8-sig")
    except OSError as e:
        print(f"⚠️ 读取 IP 同步文件失败 ({path}): {e}")
        return None

    first_line = next((line.strip() for line in raw.splitlines() if line.strip()), "")
    if not first_line:
        return None

    host = first_line
    port = default_port
    if ":" in first_line:
        host_part, port_part = first_line.rsplit(":", 1)
        host = host_part.strip()
        try:
            port = int(port_part.strip())
            if not (1 <= port <= 65535):
                return None
        except ValueError:
            return None

    try:
        ipv4 = ipaddress.IPv4Address(host)
    except ValueError:
        print(f"⚠️ IP 同步文件内容不是合法的 IPv4 地址: {first_line!r}")
        return None

    if ipv4.is_unspecified:
        return None

    return f"{ipv4}:{port}"


def _connect_once(device_addr: Optional[str]):
    if device_addr:
        if ":" in device_addr:
            res = adbutils.adb.connect(device_addr, timeout=5.0)
            print(f"📡 无线 ADB 状态: {res.strip()}")
        d = u2.connect(device_addr)
    else:
        d = u2.connect()

    brand = d.device_info.get("brand", "")
    model = d.device_info.get("model", "")
    print(f"✅ 手机连接成功！设备型号: {brand} {model}")
    d.screen_on()
    return d


def connect_device(
    device_addr: Optional[str] = None,
    max_wait: float = 90.0,
    retry_interval: float = 5.0,
):
    """
    基础环境初始化与设备连接。
    当未显式传入 device_addr 时，动态读取 .env 中 DEVICE_IP_FILE 指向的同步文件（支持纯 IPv4 自动补 :5555 或 IPv4:Port）；
    若未配置同步文件或无线暂不可达，支持开机等网/等同步重试与 USB 兜底自愈。
    :param device_addr: 手动指定设备无线地址 (IP:Port) 或序列号；传 None 时自动从 DEVICE_IP_FILE 读取；传 "" 时强制按 USB 默认连接
    :param max_wait: 最大等待重试时长（秒），默认 90.0 秒
    :param retry_interval: 重试间隔（秒），默认 5.0 秒
    :return: uiautomator2 设备对象
    """
    load_env()

    explicit_mode = device_addr is not None
    explicit_addr = device_addr.strip() or None if explicit_mode else None
    ip_file = os.getenv("DEVICE_IP_FILE", "").strip() or None

    default_port = 5555
    if explicit_addr and ":" in explicit_addr:
        try:
            default_port = int(explicit_addr.rsplit(":", 1)[1])
        except ValueError:
            pass

    interval = max(1.0, retry_interval)
    deadline = time.monotonic() + max(0.0, max_wait)
    attempt = 0
    last_error: Optional[Exception] = None
    last_logged_file_addr: Optional[str] = None

    while True:
        attempt += 1
        target_addr: Optional[str] = None

        if explicit_mode:
            target_addr = explicit_addr
        else:
            file_addr = _read_addr_from_ip_file(ip_file, default_port=default_port)
            if file_addr:
                if file_addr != last_logged_file_addr:
                    print(f"📄 从同步文件读取到手机地址: {file_addr} ({ip_file})")
                    last_logged_file_addr = file_addr
                target_addr = file_addr

        if target_addr:
            print(f"🔄 正在尝试连接手机 ({target_addr})...")
        else:
            print("🔄 正在尝试通过 USB/默认方式连接手机（未读取到有效无线 IP）...")

        try:
            return _connect_once(target_addr)
        except Exception as e:
            last_error = e
            print(f"⚠️ 第 {attempt} 次连接失败 ({target_addr or 'USB'}): {e}")

        if target_addr and ":" in target_addr:
            usb_serial = _try_usb_fallback(default_port)
            if usb_serial:
                try:
                    return _connect_once(target_addr)
                except Exception:
                    try:
                        print(f"🔌 回退为直接通过 USB ({usb_serial}) 连接...")
                        return _connect_once(usb_serial)
                    except Exception as usb_err:
                        last_error = usb_err

        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        sleep_sec = min(interval, remaining)
        print(f"⏳ {sleep_sec:.0f} 秒后重试连接（剩余等待窗口 {remaining:.0f} 秒）...")
        time.sleep(sleep_sec)

    print(f"❌ 手机连接超时失败: {last_error}")
    sys.exit(1)


def is_screen_locked(d) -> bool:
    """
    检查手机当前是否处于锁屏（Keyguard）状态。
    适配 ColorOS 16 / AOSP 的 dumpsys window policy 输出，同时兼容传统字段。
    """
    try:
        policy = d.shell("dumpsys window policy").output
        section = policy.split("KeyguardServiceDelegate", 1)[-1]
        for key in ("showing=", "mIsShowing="):
            match = re.search(rf"\b{key}(true|false)\b", section)
            if match:
                return match.group(1) == "true"

        window_dump = d.shell("dumpsys window").output
        for pattern in (r"mDreamingLockscreen=(true|false)", r"isStatusBarKeyguard=(true|false)"):
            match = re.search(pattern, window_dump)
            if match:
                return match.group(1) == "true"
    except Exception as e:
        print(f"⚠️ 检测锁屏状态失败，保守按已锁屏处理: {e}")
        return True

    return False


def ensure_unlocked(d, pin: Optional[str] = None, max_attempts: int = 2) -> bool:
    """
    确保手机处于亮屏且已解锁状态。若已在桌面则直接跳过，不触发误滑操作。
    :param d: uiautomator2 设备对象
    :param pin: 数字锁屏密码；传 None 时自动从 .env 读取 LOCK_PIN
    :param max_attempts: 最大解锁尝试次数
    :return: 解锁成功返回 True，失败返回 False
    """
    load_env()
    resolved_pin = (pin if pin is not None else os.getenv("LOCK_PIN", "")).strip()

    if not is_screen_locked(d):
        d.shell("input keyevent 224")
        print("🔓 手机已处于解锁状态，无需解锁")
        return True

    print("🔒 检测到手机处于锁屏状态，准备自动解锁...")

    w, h = d.window_size()
    start_x = int(w * 0.35)
    start_y = int(h * 0.58)
    end_y = int(h * 0.20)

    for attempt in range(1, max_attempts + 1):
        print(f"🔑 正在执行第 {attempt}/{max_attempts} 次解锁...")
        # KEYCODE_WAKEUP (224) 只点亮屏幕，不会像 POWER 键那样在已亮屏时误熄屏
        d.shell("input keyevent 224")
        time.sleep(0.8)

        # 从屏幕中偏左区域上滑调出密码界面，避开屏下指纹图标及底部手势区
        d.shell(f"input swipe {start_x} {start_y} {start_x} {end_y} 200")
        time.sleep(0.8)

        if not is_screen_locked(d):
            print("🔓 滑动后已直接解锁！")
            return True

        if not resolved_pin:
            print("❌ 手机需要锁屏密码，但未在 .env 中配置 LOCK_PIN！")
            return False

        d.shell(f"input text {shlex.quote(resolved_pin)}")
        time.sleep(1.2)

        if not is_screen_locked(d):
            print("🔓 密码穿透解锁成功！")
            return True

        # 部分设置需要回车确认
        d.shell("input keyevent 66")
        time.sleep(1.0)
        if not is_screen_locked(d):
            print("🔓 密码确认解锁成功！")
            return True

        print(f"⚠️ 第 {attempt} 次解锁未进入桌面")

    print("❌ 自动解锁失败，请检查 .env 中的 LOCK_PIN 或手机锁屏状态")
    return False


def restart_app(d, package_name: str, wait_time: float = 5.0):
    """
    强制杀后台并重新拉起指定 APP，确保纯净初始环境
    :param d: uiautomator2 设备对象
    :param package_name: 应用包名
    :param wait_time: 启动后预留的加载缓冲时间
    """
    print(f"🧹 正在清理后台进程: {package_name}...")
    d.app_stop(package_name)
    time.sleep(1.0)

    print(f"🚀 正在启动 APP: {package_name}...")
    d.app_start(package_name)

    print(f"⏳ 等待 APP 加载，预留 {wait_time} 秒...")
    time.sleep(wait_time)


def back_to_app(d, package_name: str):
    """
    检查当前前台 APP 是否偏离，若偏离则杀掉偏离进程并强制拉回
    :param d: uiautomator2 设备对象
    :param package_name: 期望保持前台的应用包名
    """
    current_pkg = d.app_current().get("package")
    if current_pkg != package_name:
        print(f"⚠️ 发现当前偏离到其它APP ({current_pkg})，正在强制拉回({package_name})...")
        # recent 切换后前台可能是桌面，杀桌面会崩系统界面
        if current_pkg not in ("com.android.launcher", "com.android.systemui"):
            d.app_stop(current_pkg)
        d.app_start(package_name)
        time.sleep(2.5)
