import sys
import time
from typing import Optional
import uiautomator2 as u2
import adbutils

# 防止在 Windows 终端/计划任务下打印表情符号时因 GBK 编码报错
if sys.platform == "win32" and hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception as exception:
        print(exception)
        pass

DEFAULT_DEVICE_ADDR = "10.181.126.237:5555"


def connect_device(device_addr: Optional[str] = DEFAULT_DEVICE_ADDR):
    """
    基础环境初始化与设备连接。
    默认自动通过无线 ADB 连接指定设备，无需手动在终端执行 adb connect。
    :param device_addr: 设备无线地址 (IP:Port) 或设备序列号。若传 None 则按 USB 默认方式连接。
    :return: uiautomator2 设备对象
    """
    if device_addr:
        print(f"🔄 正在尝试连接手机 ({device_addr})...")
        # 若是无线网络地址格式 (IP:Port)，自动进行 adb connect 握手
        if ":" in device_addr:
            try:
                res = adbutils.adb.connect(device_addr, timeout=5.0)
                print(f"📡 无线 ADB 状态: {res.strip()}")
            except Exception as e:
                print(f"⚠️ 无线 ADB 自动连接提示: {e}")
    else:
        print("🔄 正在尝试通过 USB/默认方式连接手机...")

    try:
        d = u2.connect(device_addr) if device_addr else u2.connect()
        brand = d.device_info.get("brand", "")
        model = d.device_info.get("model", "")
        print(f"✅ 手机连接成功！设备型号: {brand} {model}")

        # 保持屏幕常亮并解锁
        d.screen_on()
        return d
    except Exception as e:
        print(f"❌ 手机连接失败: {e}")
        exit(1)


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
