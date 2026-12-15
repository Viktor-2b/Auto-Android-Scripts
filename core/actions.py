import random
import time
from typing import List, Optional, Tuple, Union


def _sleep_pre(pre_delay: float) -> None:
    time.sleep(pre_delay + random.uniform(0.05, 0.35))


def _sleep_post(post_delay: float) -> None:
    extra = random.uniform(0.0, min(post_delay * 0.35, 1.2)) if post_delay > 0 else 0.0
    time.sleep(post_delay + extra)


def _jitter_pos(pos) -> Tuple[float, float]:
    x, y = float(pos[0]), float(pos[1])
    if 0.0 <= x <= 1.0 and 0.0 <= y <= 1.0:
        return (
            max(0.01, min(0.99, x + random.uniform(-0.005, 0.005))),
            max(0.01, min(0.99, y + random.uniform(-0.005, 0.005))),
        )
    return x + random.uniform(-6.0, 6.0), y + random.uniform(-6.0, 6.0)


def _click_ui_obj_human(d, ui_obj) -> None:
    lx, ly, rx, ry = ui_obj.bounds()
    dx = (rx - lx) * 0.2
    dy = (ry - ly) * 0.2
    x = int(random.uniform((lx + rx) / 2 - dx, (lx + rx) / 2 + dx))
    y = int(random.uniform((ly + ry) / 2 - dy, (ly + ry) / 2 + dy))
    d.click(max(lx, min(rx, x)), max(ly, min(ry, y)))


def _build_bezier_points(
    sx: float,
    sy: float,
    ex: float,
    ey: float,
    n_points: int,
) -> List[Tuple[float, float]]:
    cx = max(0.08, min(0.92, (sx + ex) / 2 + random.uniform(-0.05, 0.05)))
    cy = max(0.08, min(0.92, (sy + ey) / 2 + random.uniform(-0.03, 0.03)))
    points: List[Tuple[float, float]] = []
    for i in range(n_points):
        u = i / (n_points - 1)
        # ease-out 分布：起手略快、末端渐缓，模拟真实拇指滑动节奏
        t = 1.0 - (1.0 - u) ** 1.6
        px = (1.0 - t) ** 2 * sx + 2.0 * (1.0 - t) * t * cx + t ** 2 * ex
        py = (1.0 - t) ** 2 * sy + 2.0 * (1.0 - t) * t * cy + t ** 2 * ey
        points.append((max(0.05, min(0.95, px)), max(0.05, min(0.95, py))))
    return points


def click_and_wait(
    d,
    ui_obj=None,
    key_name: Optional[str] = None,
    pos: Optional[Union[Tuple[float, float], list]] = None,
    timeout: float = 2.0,
    pre_delay: float = 0.1,
    post_delay: float = 1.5,
    repeat_times: int = 1,
) -> bool:
    """
    等待并点击 UI 元素，或者执行物理按键，或者坐标点击（内置拟人化随机偏移与停顿抖动）
    :param d: uiautomator2 设备对象
    :param ui_obj: 预先定义好的 uiautomator2 UI对象
    :param key_name: 物理按键名称（如 "back", "home", "enter"），传入此值将忽略其他参数
    :param pos: 坐标元组 (x, y)，支持比例坐标(0~1)或绝对像素坐标。如 (0.5, 0.25)
    :param timeout: 等待元素出现的最大时长（秒）
    :param pre_delay: 操作前停顿缓冲的基准时长（秒）
    :param post_delay: 操作后停顿缓冲的最小基准时长（秒）
    :param repeat_times: 重复次数
    :return: 成功执行返回 True，否则返回 False
    """
    for _ in range(repeat_times):
        _sleep_pre(pre_delay)
        if key_name:
            print(f"🔙 执行物理按键操作: [{key_name}]...")
            d.press(key_name)
            _sleep_post(post_delay)
            continue

        if pos and isinstance(pos, (list, tuple)) and len(pos) == 2:
            jx, jy = _jitter_pos(pos)
            print(f"📍 执行坐标点击: [X: {jx:.3f}, Y: {jy:.3f}]...")
            d.click(jx, jy)
            _sleep_post(post_delay)
            continue

        if ui_obj is not None:
            print(f"🔍 正在等待元素: [{ui_obj.selector}]...")
            if ui_obj.wait(timeout=timeout):
                print("🎯 成功找到并点击预定义元素")
                _click_ui_obj_human(d, ui_obj)
                _sleep_post(post_delay)
                continue
            else:
                print("⚠️ 等待超时，未找到预定义元素")
                return False

        print("⚠️ 警告: 未传入任何有效操作指令(ui_obj/key_name/pos)！")
        return False
    return True


def scroll_by_ratio(
    d,
    dy_ratio: float = -0.25,
    start_x: float = 0.5,
    start_y: float = 0.75,
    post_delay: float = 0.5,
    repeat_times: int = 1,
):
    """
    根据屏幕高度比例执行拟人化竖直弧线滑动
    :param d: uiautomator2 设备对象
    :param dy_ratio: 滑动比例。负数代表手指上滑(页面内容向下拉)，正数代表手指向下滑(页面内容向上拉)
    :param start_x: 起始X轴基准比例，默认 0.5 (屏幕水平中央)
    :param start_y: 起始Y轴基准比例，默认 0.75 (屏幕偏下区域起手)
    :param post_delay: 滑动后等待页面DOM加载渲染的最小基准时长
    :param repeat_times: 重复滑动次数
    """
    for _ in range(repeat_times):
        print(f"⏬ 正在按比例 ({dy_ratio:.3f}) 滑动屏幕...")

        sx = max(0.15, min(0.85, start_x + random.uniform(-0.08, 0.08)))
        sy = max(0.10, min(0.90, start_y + random.uniform(-0.04, 0.04)))
        ex = max(0.10, min(0.90, sx + random.uniform(-0.04, 0.04)))
        # 安全锁：强制限制终点 Y 坐标在 0.08 到 0.92 之间，防止触发 Android 系统顶部/底部的全面屏手势
        ey = max(0.08, min(0.92, sy + dy_ratio + random.uniform(-0.03, 0.03)))

        n_points = random.randint(6, 8)
        points = _build_bezier_points(sx, sy, ex, ey, n_points)
        seg_duration = max(0.02, random.uniform(0.25, 0.48) / (n_points - 1))

        d.swipe_points(points, duration=seg_duration)
        _sleep_post(post_delay)
