"""
哈啰激励视频广告通用处理引擎。

按“交互机制（Handler 策略）”而非广告主商品内容划分，拆分为：
1. 获赏状态判定（区分顶部 SDK 状态栏与正文诱饵文案）
2. 可插拔交互策略列表 AD_HANDLERS（新增广告类型只需追加 Handler 函数）
3. 多步关闭闭环 + 翻倍领奖 + 弹窗续播（「下一个视频 / 继续看」）
"""

import re
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable, List, Optional, Tuple

import uiautomator2 as u2

from core import click_and_wait, scroll_by_ratio
from apps.hellobike.config import (
    PACKAGE_NAME,
    REWARD_ACTION_BTN,
    REWARD_CLOSE_BTN,
    REWARD_DIALOG_HOST,
    WELFARE_PAGE_CONTAINER,
)
from apps.hellobike.utils import back_to_hello, leave_and_return, watch_double_ads

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
UNKNOWN_AD_DIR = PROJECT_ROOT / "debug" / "unknown_ads"

BOUNDS_RE = re.compile(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]")
STRONG_REWARD_KEYWORDS = (
    "奖励已领取",
    "已获得奖励",
    "已获得惊喜奖励",
    "恭喜提前获得奖励",
    "恭喜完成任务",
    "已发放",
)


class UnknownAdError(RuntimeError):
    """遇到未分类或无法退出的新形态广告时抛出，便于立即停止脚本并保留现场快照分析。"""

    def __init__(self, snapshot_dir: Path, reason: str, app_info: dict):
        self.snapshot_dir = snapshot_dir
        self.reason = reason
        self.app_info = app_info
        super().__init__(
            f"遇到未识别/未处理广告 ({reason})，现场 UI 树与截图已保存至: {snapshot_dir} "
            f"(activity={app_info.get('activity', '')})"
        )


@dataclass
class AdState:
    start_time: float
    speedup_count: int = 0
    did_jump: bool = False
    did_lottery: bool = False
    blank_bar_attempts: int = 0
    any_handled: bool = False
    current_activity: str = ""
    matched_handlers: List[str] = field(default_factory=list)


def _safe_app_current(d, retries: int = 3) -> dict:
    """对 d.app_current() 做瞬态 ADB socket 异常重试（缓解 Windows 长时间运行下的 WinError 10048）。"""
    for attempt in range(retries):
        try:
            return d.app_current()
        except (u2.exceptions.AdbShellError, OSError) as e:
            if attempt == retries - 1:
                raise
            print(f"⚠️ d.app_current() 瞬态 ADB 异常，重试 ({attempt + 1}/{retries}): {e}")
            time.sleep(1.5)
    return {}


def parse_ui_nodes(d, xml_str: Optional[str] = None) -> List[dict]:
    """解析当前 UI 树为带归一化坐标的节点列表。"""
    if xml_str is None:
        for attempt in range(3):
            try:
                xml_str = d.dump_hierarchy()
                break
            except (u2.exceptions.AdbShellError, u2.exceptions.RPCUnknownError, OSError) as e:
                if attempt == 2:
                    raise
                print(f"⚠️ dump_hierarchy 瞬态异常，重试 ({attempt + 1}/3): {e}")
                time.sleep(1.5)
    w, h = d.window_size()
    root = ET.fromstring(xml_str)
    nodes: List[dict] = []
    for node in root.iter("node"):
        text = (node.attrib.get("text") or node.attrib.get("content-desc") or "").strip()
        rid = node.attrib.get("resource-id", "")
        cls = node.attrib.get("class", "")
        pkg = node.attrib.get("package", "")
        m = BOUNDS_RE.match(node.attrib.get("bounds", ""))
        cx = cy = bw = bh = -1.0
        pw = ph = 0
        if m and w and h:
            left, top, right, bottom = map(int, m.groups())
            pw = max(0, right - left)
            ph = max(0, bottom - top)
            cx = (left + right) / 2.0 / w
            cy = (top + bottom) / 2.0 / h
            bw = pw / float(w)
            bh = ph / float(h)
        nodes.append({"text": text, "rid": rid, "cls": cls, "pkg": pkg, "cx": cx, "cy": cy, "bw": bw, "bh": bh, "pw": pw, "ph": ph})
    return nodes


def _app_content_signature(nodes: List[dict]) -> Tuple[Tuple[str, str], ...]:
    """提取非系统状态栏节点的 (resource-id, text) 签名，用于检测界面是否长时间静止无响应。"""
    return tuple(
        (n["rid"], n["text"])
        for n in nodes
        if n["pkg"] != "com.android.systemui" and (n["text"] or n["rid"])
    )


def save_unknown_ad_snapshot(d, reason: str, state: Optional[AdState] = None) -> Path:
    """
    将未分类/卡死的广告页面现场保存至 debug/unknown_ads/<timestamp>_<reason>/：
    - ui_tree.xml: 完整 UI 层级树
    - screen.png: 当前屏幕截图
    - info.txt: 前台包名/Activity、耗时、已触发策略及非状态栏文本摘要
    """
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_dir = UNKNOWN_AD_DIR / f"{ts}_{reason}"
    out_dir.mkdir(parents=True, exist_ok=True)

    cur = _safe_app_current(d)
    xml_str = d.dump_hierarchy()
    (out_dir / "ui_tree.xml").write_text(xml_str, encoding="utf-8")

    try:
        d.screenshot(str(out_dir / "screen.png"))
    except Exception as e:
        print(f"⚠️ 保存未知广告截图失败: {e}")

    nodes = parse_ui_nodes(d, xml_str=xml_str)
    elapsed = (time.monotonic() - state.start_time) if state else 0.0
    lines = [
        f"timestamp: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        f"reason: {reason}",
        f"package: {cur.get('package', '')}",
        f"activity: {cur.get('activity', '')}",
        f"elapsed_sec: {elapsed:.1f}",
        f"matched_handlers: {state.matched_handlers if state else []}",
        "",
        "--- Non-SystemUI Nodes (text / rid) ---",
    ]
    for n in nodes:
        if n["pkg"] == "com.android.systemui":
            continue
        if n["text"] or n["rid"]:
            cls_short = n["cls"].rsplit(".", 1)[-1]
            lines.append(f"({n['cx']:.3f},{n['cy']:.3f}) [{cls_short}] rid={n['rid']!r} text={n['text']!r}")
    (out_dir / "info.txt").write_text("\n".join(lines), encoding="utf-8")

    print("=" * 50)
    print(f"📸 已捕获未知/未处理广告现场 ({reason})！")
    print(f"📂 目录: {out_dir}")
    print(f"📱 Activity: {cur.get('package', '')} / {cur.get('activity', '')}")
    print("=" * 50)
    return out_dir


def is_on_welfare_home(d) -> bool:
    return d(resourceId=WELFARE_PAGE_CONTAINER).exists()


def is_reward_dialog_showing(d) -> bool:
    return d(resourceId=REWARD_DIALOG_HOST).exists()


def is_reward_achieved(nodes: List[dict], activity: str = "", elapsed_sec: float = 0.0) -> bool:
    """判断当前广告是否已达成领奖条件，避免被广告正文“惊喜福利/恭喜获得限时奖励”误判。"""
    app_nodes = [n for n in nodes if n["pkg"] != "com.android.systemui"]
    top_texts = [n["text"] for n in app_nodes if 0.0 <= n["cy"] <= 0.22 and n["text"]]
    all_texts = [n["text"] for n in app_nodes if n["text"]]

    if any(k in t for t in all_texts for k in STRONG_REWARD_KEYWORDS):
        return True
    if any("恭喜获得奖励" in t for t in top_texts):
        return True
    # ToBid / Windmill 等短倒计时插屏广告（如红果免费短剧）：倒计时结束后变为「关闭」或无数字「跳过」，直接可关
    for n in app_nodes:
        if n["rid"].endswith("tobid_interstitial_skip_text") and n["text"]:
            if not re.search(r"\d", n["text"]):
                return True
    if "InterstitialView" in activity or any("tobid_interstitial" in n["rid"] for n in app_nodes):
        if any(n["text"] in ("关闭", "跳过") and 0.0 <= n["cy"] <= 0.28 for n in app_nodes):
            return True
    # Sigmob 等广告尾页：顶部无倒计时数字，且出现纯关闭叉子 close_btn，或试玩尾页 gameDiv + 右上角「>」图标
    has_top_digits = any(re.search(r"\d", t) for t in top_texts)
    if not has_top_digits:
        for n in app_nodes:
            if n["rid"] == "close_btn" and n["text"] == "" and 0.0 < n["bw"] <= 0.12:
                return True
        if (
            "sigmob" in activity.lower()
            and elapsed_sec >= 5.0
            and any(n["rid"] == "gameDiv" for n in app_nodes)
            and find_top_right_close_pos(app_nodes) is not None
        ):
            return True
    # 穿山甲信息流下滑浏览广告（rid="_scrollView"）：顶部原本有「再逛XX秒后可领奖」，
    # 倒计时结束或加速完成后该提示消失，直接通过左上角返回箭头退出领奖
    if (
        elapsed_sec >= 5.0
        and any(n["rid"] == "_scrollView" for n in app_nodes)
        and not any(re.search(r"再逛\d+秒|\d+\s*[sS秒]后", t) for t in all_texts)
        and find_top_left_close_pos(app_nodes) is not None
    ):
        return True
    # 哈啰 RewardProxyActivity 半屏插屏广告（如优量汇微信小店插屏）：无倒计时，等 5 秒后可直接点卡片关闭 X
    if (
        "RewardProxyActivity" in activity
        and elapsed_sec >= 5.0
        and not any(re.search(r"\d+\s*[sS秒]|跳过\s*[|｜]\s*\d+", t) for t in all_texts)
        and (find_top_right_close_pos(app_nodes) is not None or find_card_close_pos(app_nodes) is not None)
    ):
        return True
    return False


def parse_experience_seconds(texts: List[str], default: int = 20) -> int:
    joined = " ".join(texts)
    m = re.search(r"(?:体验|试玩|浏览|停留|去逛)\D{0,6}(\d+)\s*[sS秒]", joined)
    if m:
        sec = int(m.group(1))
        if 3 <= sec <= 45:
            return sec
    return default


def _safe_click(d, **kwargs) -> bool:
    """对广告动态页面中的 click_and_wait 做瞬态异常保护（如页面刚切换触发 StaleObjectException）。"""
    try:
        return click_and_wait(d, **kwargs)
    except (u2.exceptions.UiObjectNotFoundError, u2.exceptions.RPCUnknownError) as e:
        print(f"⚠️ 广告界面瞬态切换导致点击失效，将在下一轮重新检测: {e}")
        time.sleep(1.0)
        return False


def trigger_background_jump(d, ui_obj, wait_sec: float) -> bool:
    """
    点击跳转 CTA 后统一走 leave_and_return：
    - 先检测点击前后 package/activity 是否发生变化；若仍停留在同一页面（点到非可点击文本/无效区域），
      直接返回 False，不浪费时间切后台，也不锁死 state.did_jump。
    - 若弹出系统授权弹窗或跳到第三方 App，统一走 leave_and_return 切任务栏停留 wait_sec 秒再回哈啰。
    """
    before = _safe_app_current(d)
    before_pkg = before.get("package", "")
    before_act = before.get("activity", "")

    if not _safe_click(d, ui_obj=ui_obj, post_delay=1.5):
        return False

    after = _safe_app_current(d)
    after_pkg = after.get("package", "")
    after_act = after.get("activity", "")

    if after_pkg == before_pkg and after_act == before_act:
        print(f"⚠️ 点击跳转 CTA 后页面无变化 ({after_pkg}/{after_act})，视为无效点击")
        return False

    leave_and_return(d, wait_sec=wait_sec, force_recent=True, already_waited=1.5)
    return True


# ---------------------------------------------------------------------------
# 可插拔广告交互策略（Handler）：返回 True 表示本轮已执行动作
# ---------------------------------------------------------------------------

AdHandler = Callable[[object, List[dict], List[str], List[str], AdState], bool]


def _handle_blank_action_bar(d, nodes, texts, top_texts, state: AdState) -> bool:
    """Sigmob 等跳微信/授权后返回残留的无文字黑屏 android:id/action_bar 空白落地页：先按返回键，必要时补点左上角返回箭头。"""
    if texts or state.blank_bar_attempts >= 2:
        return False
    if not any(n["rid"] == "android:id/action_bar" for n in nodes):
        return False
    if not state.did_jump and (time.monotonic() - state.start_time <= 5.0):
        return False
    state.blank_bar_attempts += 1
    if state.blank_bar_attempts == 1:
        print("↩️ 命中【黑屏空白 action_bar 落地页】，按返回键回到广告主界面")
        _safe_click(d, key_name="back", post_delay=2.0)
    else:
        left_pos = find_top_left_close_pos(nodes)
        if left_pos:
            print(f"↩️ 黑屏空白落地页补点左上角返回箭头 ({left_pos[0]:.3f}, {left_pos[1]:.3f})")
            _safe_click(d, pos=left_pos, post_delay=2.0)
        else:
            _safe_click(d, key_name="back", post_delay=2.0)
    return True


def _handle_retention_dialog(d, nodes, texts, top_texts, state: AdState) -> bool:
    """挽留弹窗：优先点「查看广告详情」直接跳转拿奖，否则点继续观看。"""
    if not any(k in t for t in texts for k in ("确定要退出", "放弃奖励", "放弃获得奖励")):
        return False
    detail_btn = d(text="查看广告详情")
    if detail_btn.exists():
        print("↩️ 挽留弹窗命中【查看广告详情】，走跳转切后台拿奖")
        if trigger_background_jump(d, detail_btn, wait_sec=6.0):
            state.did_jump = True
        return True
    resume_btn = d(textMatches="去领取奖励|继续观看|继续看视频|继续体验")
    if resume_btn.exists():
        print(f"↩️ 挽留弹窗恢复观看: {resume_btn.get_text()}")
        _safe_click(d, ui_obj=resume_btn, post_delay=1.5)
        return True
    return False


def _handle_background_speedup(d, nodes, texts, top_texts, state: AdState) -> bool:
    """后台计时加速类（穿山甲等：我要加速 / 点我加速 / 我要更快拿奖 / 我要减广告时长 / 我要立即领奖；支持同广告二次弹窗加速）。"""
    if state.speedup_count >= 3:
        return False
    accel_btn = d(textMatches=r"^(我要加速|我要更快拿奖|我要减广告时长|立即前往加速|我要立即领奖|点我加速)$")
    if not accel_btn.exists():
        return False
    sec = parse_experience_seconds(texts, default=20)
    wait_sec = float(sec + 2)
    try:
        btn_text = accel_btn.get_text()
    except (u2.exceptions.UiObjectNotFoundError, u2.exceptions.RPCUnknownError):
        return False
    print(f"⚡ 命中【后台计时加速类】: {btn_text}（解析体验 {sec}s，切后台等待 {wait_sec:.0f}s）")
    if btn_text == "点我加速":
        _safe_click(d, ui_obj=accel_btn, post_delay=1.5)
        if d(text="我要加速").exists(timeout=1.5):
            ok = trigger_background_jump(d, d(text="我要加速"), wait_sec=wait_sec)
        else:
            _safe_click(d, key_name="recent", post_delay=wait_sec)
            back_to_hello(d)
            ok = True
    else:
        ok = trigger_background_jump(d, accel_btn, wait_sec=wait_sec)
    if ok:
        state.speedup_count += 1
    return ok


def _handle_early_jump(d, nodes, texts, top_texts, state: AdState) -> bool:
    """Sigmob / 穿山甲等「提前领奖 / 提前领取奖励 / 点击去逛Ns立即领奖 -> 立即前往」跳转类。"""
    if state.did_jump:
        return False
    joined = " ".join(texts)
    # 穿山甲「任选商品加入购物车 可免看此广告」前 20 秒底层的「立即前往」不可点，等出现「去体验」再点
    if "任选商品加入购物车" in joined and "去体验" not in joined:
        return False
    if any(k in t for t in texts for k in ("提前领取奖励", "提前领奖", "立即领奖", "可提前", "点击去逛")) and d(text="立即前往").exists():
        sec = parse_experience_seconds(texts, default=4)
        wait_sec = float(sec + 2)
        print(f"⚡ 命中【提前领奖跳转类】: 立即前往（解析 {sec}s，切后台等待 {wait_sec:.0f}s）")
        if trigger_background_jump(d, d(text="立即前往"), wait_sec=wait_sec):
            state.did_jump = True
            return True
    return False


def _handle_click_to_reward(d, nodes, texts, top_texts, state: AdState) -> bool:
    """优量汇等顶部倒计时结束后要求「点击广告 / 跳转App 即可得奖」的跳转类（不含 Sigmob 顶部「点击领取奖励」）。"""
    if state.did_jump:
        return False
    top_joined = " ".join(top_texts)
    if re.search(r"\d+\s*秒后", top_joined):
        return False
    if not any(k in top_joined for k in ("点击广告", "点击下载", "成功跳转", "跳转App", "跳转详情页")):
        return False

    cta = d(textMatches=r"^(点击广告拿奖励|点击打开或下载第三方应用|立即打开|查看详情|立即抢购|了解更多|立即领取|立即下载|去看看|立即前往)$")
    if not cta.exists():
        cta = d(textMatches=r".*(点击广告|点击打开或下载|立即领取|查看详情|立即打开|立即前往).*")
    if not cta.exists():
        return False

    try:
        cta_text = cta.get_text()
    except (u2.exceptions.UiObjectNotFoundError, u2.exceptions.RPCUnknownError):
        return False
    print(f"🔗 命中【点击跳转得奖类】: {cta_text}")
    if trigger_background_jump(d, cta, wait_sec=6.0):
        state.did_jump = True
        return True
    return False


def _handle_generic_jump(d, nodes, texts, top_texts, state: AdState) -> bool:
    """通用跳转 CTA 兜底（无体验秒数要求、非插屏短倒计时广告、非 Sigmob 试玩加载页，且已播放超过 6 秒）。"""
    if state.did_jump or (time.monotonic() - state.start_time <= 6.0):
        return False
    act = state.current_activity or _safe_app_current(d).get("activity", "")
    # 插屏类广告（如红果免费短剧 ToBid InterstitialView、哈啰 RewardProxyActivity 半屏卡片）只需等几秒直接关闭即可领奖，不点广告 CTA
    if "InterstitialView" in act or "RewardProxyActivity" in act:
        return False
    if any("tobid_interstitial" in n["rid"] for n in nodes):
        return False
    if any(re.search(r"跳过\s*[|｜]\s*\d+", t) for t in texts):
        return False
    # Sigmob 自身有「提前领取奖励 -> 立即前往」或倒计时，不要乱点底层非按钮「查看详情」
    if "sigmob" in act.lower():
        return False
    top_joined = " ".join(top_texts)
    if re.search(r"\d+\s*秒后", top_joined):
        return False
    if any(re.search(r"(?:体验|浏览)\D{0,4}\d+\s*秒", t) for t in texts):
        return False
    open_btn = d(textMatches=r"^(立即打开|查看详情|立即抢购|了解更多|立即领取|点击打开或下载第三方应用)$")
    if not open_btn.exists():
        return False
    try:
        open_text = open_btn.get_text()
    except (u2.exceptions.UiObjectNotFoundError, u2.exceptions.RPCUnknownError):
        return False
    print(f"🔗 命中【通用跳转类】: {open_text}")
    if trigger_background_jump(d, open_btn, wait_sec=6.0):
        state.did_jump = True
        return True
    return False


def _handle_scroll_ad(d, nodes, texts, top_texts, state: AdState) -> bool:
    """滑动浏览类广告（抖音 / 直播间 / 商品列表 / 穿山甲「再逛XX秒后可领奖」信息流等）。"""
    if not any(re.search(r"去抖音看|进入直播间|月销量|上下滑动浏览|下滑浏览|滑动浏览|再逛\d+秒", t) for t in texts):
        return False
    print("👆 命中【滑动浏览类】，向下滑动浏览")
    scroll_by_ratio(d, dy_ratio=-0.45, post_delay=2.0)
    return True


def _handle_lottery_ad(d, nodes, texts, top_texts, state: AdState) -> bool:
    """抽奖互动类广告。"""
    if state.did_lottery or not d(text="抽奖").exists():
        return False
    print("🎰 命中【抽奖互动类】")
    _safe_click(d, ui_obj=d(text="抽奖"), post_delay=3.0)
    state.did_lottery = True
    return True


AD_HANDLERS: List[AdHandler] = [
    _handle_blank_action_bar,
    _handle_retention_dialog,
    _handle_background_speedup,
    _handle_early_jump,
    _handle_click_to_reward,
    _handle_scroll_ad,
    _handle_lottery_ad,
    _handle_generic_jump,
]


# ---------------------------------------------------------------------------
# 关闭广告 & 单条/连续视频广告执行闭环
# ---------------------------------------------------------------------------


def find_top_right_close_pos(nodes: List[dict]) -> Optional[Tuple[float, float]]:
    """在右上角区域查找小尺寸关闭图标（兼容 clickable=false 的优量汇 X 与 Sigmob 试玩尾页 > 按钮）。"""
    candidates = []
    for n in nodes:
        if n["pkg"] == "com.android.systemui":
            continue
        if (
            n["cx"] > 0.78
            and 0.04 < n["cy"] < 0.18
            and 0.015 <= n["bw"] <= 0.18
            and 0.01 <= n["bh"] <= 0.09
            and n["cls"] in ("android.widget.ImageView", "android.widget.Image", "android.view.View", "android.widget.TextView")
        ):
            if n["text"] and n["text"] not in ("×", "X", "x", "关闭", "跳过"):
                continue
            candidates.append(n)
    if not candidates:
        return None
    candidates.sort(key=lambda n: (0 if "Image" in n["cls"] else 1, -n["cx"]))
    return (candidates[0]["cx"], candidates[0]["cy"])


def find_top_left_close_pos(nodes: List[dict]) -> Optional[Tuple[float, float]]:
    """在左上角区域查找关闭/返回图标（如穿山甲电商浏览页 svg%3e 与信息流浏览页 RelativeLayout 返回箭头）。"""
    candidates = []
    for n in nodes:
        if n["pkg"] == "com.android.systemui":
            continue
        if (
            0.02 < n["cx"] < 0.16
            and 0.04 < n["cy"] < 0.14
            and 0.015 <= n["bw"] <= 0.14
            and 0.01 <= n["bh"] <= 0.08
            and n["cls"] in (
                "android.widget.Image",
                "android.widget.ImageView",
                "android.view.View",
                "android.widget.RelativeLayout",
            )
        ):
            if n["text"] and not any(k in n["text"] for k in ("svg", "close", "×", "X", "x")):
                continue
            candidates.append(n)
    if not candidates:
        return None
    candidates.sort(key=lambda n: (0 if "svg" in n["text"] else (1 if n["cls"].endswith("RelativeLayout") else 2), n["cx"]))
    return (candidates[0]["cx"], candidates[0]["cy"])


def find_card_close_pos(nodes: List[dict]) -> Optional[Tuple[float, float]]:
    """在半屏插屏卡片右侧（如 RewardProxyActivity 优量汇卡片右下角圆圈 X）查找小尺寸近方形关闭图标。"""
    candidates = []
    for n in nodes:
        if n["pkg"] == "com.android.systemui" or n["text"]:
            continue
        pw, ph = n.get("pw", 0), n.get("ph", 0)
        if pw <= 0 or ph <= 0:
            continue
        aspect = pw / float(ph)
        if (
            n["cx"] > 0.75
            and 0.15 < n["cy"] < 0.90
            and 0.025 <= n["bw"] <= 0.095
            and 0.012 <= n["bh"] <= 0.05
            and 0.75 <= aspect <= 1.33
            and n["cls"] in ("android.widget.ImageView", "android.widget.Image")
        ):
            candidates.append(n)
    if not candidates:
        return None
    candidates.sort(key=lambda n: -n["cx"])
    return (candidates[0]["cx"], candidates[0]["cy"])


def close_current_ad(d, max_steps: int = 8) -> bool:
    """多步关闭广告视频页与试玩尾页，直到回到领奖弹窗或奖励金主页。"""
    tried_top_right = False
    tried_top_left = False
    tried_card_close = False
    last_close_sig: Optional[Tuple[Tuple[str, str], ...]] = None

    for step in range(1, max_steps + 1):
        if is_reward_dialog_showing(d) or is_on_welfare_home(d):
            return True

        cur_pkg = _safe_app_current(d).get("package", "")
        if cur_pkg != PACKAGE_NAME:
            if cur_pkg == "com.oplus.securitypermission":
                click_and_wait(d, key_name="back", post_delay=1.5)
            else:
                back_to_hello(d)
            continue

        quit_confirm = d(textMatches="坚持退出|残忍离开|直接退出|关闭广告|放弃奖励")
        if quit_confirm.exists():
            _safe_click(d, ui_obj=quit_confirm, post_delay=2.0)
            continue

        skip_btn = d(textMatches=r"^[\|\｜\s\u00a0]*跳过$")
        close_text_btn = d(text="关闭")
        close_id = d(resourceId="close_btn")
        tobid_skip_text = d(resourceId=f"{PACKAGE_NAME}:id/tobid_interstitial_skip_text", textMatches=r"^[^\d]+$")
        tobid_skip = d(resourceId=f"{PACKAGE_NAME}:id/tobid_interstitial_skip_ll")
        skip_match = d(textMatches=".*跳过.*")

        if skip_btn.exists():
            _safe_click(d, ui_obj=skip_btn, post_delay=2.0)
        elif tobid_skip_text.exists():
            # 优先精确点击内层「关闭」文本节点并稍作缓冲，避开外层 skip_ll / skip_shade 误触跳转
            _safe_click(d, ui_obj=tobid_skip_text, pre_delay=0.8, post_delay=2.0)
        elif tobid_skip.exists():
            _safe_click(d, ui_obj=tobid_skip, pre_delay=0.8, post_delay=2.0)
        elif close_text_btn.exists():
            _safe_click(d, ui_obj=close_text_btn, post_delay=2.0)
        elif close_id.exists():
            _safe_click(d, ui_obj=close_id, post_delay=2.0)
        elif skip_match.exists():
            _safe_click(d, ui_obj=skip_match, post_delay=2.0)
        elif d(text="已获得惊喜奖励").exists():
            hint_close = d.xpath('//android.widget.TextView[@text="已获得惊喜奖励"]/../../../android.widget.FrameLayout')
            if hint_close.exists:
                try:
                    hint_close.click()
                except Exception:
                    pass
                time.sleep(2.0)
            else:
                _safe_click(d, key_name="back", post_delay=2.0)
        else:
            nodes = parse_ui_nodes(d)
            sig = _app_content_signature(nodes)
            if sig != last_close_sig:
                tried_top_right = False
                tried_top_left = False
                tried_card_close = False
                last_close_sig = sig

            left_pos = find_top_left_close_pos(nodes)
            right_pos = find_top_right_close_pos(nodes)
            card_pos = find_card_close_pos(nodes)

            # 电商/信息流滑动浏览类（如存在「已发放」、左上角 svg X 或 _scrollView）：优先左上角返回/关闭，其余优先右上角 X
            prefer_left = any(
                n["text"] == "已发放" or "svg" in n["text"] or n["rid"] == "_scrollView"
                for n in nodes
                if n["text"] or n["rid"]
            )
            if prefer_left and left_pos and not tried_top_left:
                print(f"🚪 [关闭第 {step} 步] 点击左上角关闭图标 ({left_pos[0]:.3f}, {left_pos[1]:.3f})")
                _safe_click(d, pos=left_pos, post_delay=2.0)
                tried_top_left = True
            elif right_pos and not tried_top_right:
                print(f"🚪 [关闭第 {step} 步] 点击右上角关闭图标 ({right_pos[0]:.3f}, {right_pos[1]:.3f})")
                _safe_click(d, pos=right_pos, post_delay=2.0)
                tried_top_right = True
            elif left_pos and not tried_top_left:
                print(f"🚪 [关闭第 {step} 步] 点击左上角关闭图标 ({left_pos[0]:.3f}, {left_pos[1]:.3f})")
                _safe_click(d, pos=left_pos, post_delay=2.0)
                tried_top_left = True
            elif card_pos and not tried_card_close:
                print(f"🚪 [关闭第 {step} 步] 点击插屏卡片关闭图标 ({card_pos[0]:.3f}, {card_pos[1]:.3f})")
                _safe_click(d, pos=card_pos, post_delay=2.0)
                tried_card_close = True
            else:
                _safe_click(d, key_name="back", post_delay=2.0)

    return is_reward_dialog_showing(d) or is_on_welfare_home(d)


def handle_single_video_ad(
    d,
    max_wait_sec: float = 90.0,
    static_unhandled_sec: float = 25.0,
    stop_on_unknown: bool = True,
    verbose: bool = False,
) -> bool:
    """
    处理当前已打开的一条激励视频广告，直到完成翻倍领奖并停留在最终领奖弹窗或奖励金主页。
    不主动关闭最终弹窗，以便调用方决定是否点击「下一个视频 / 继续看」。

    当遇到未分类广告（持续 static_unhandled_sec 秒界面静止且无任何策略命中、等待超时未获赏、
    或关闭循环无法退出广告页）时，自动将 UI 树、截图与信息保存到 debug/unknown_ads/；
    当 stop_on_unknown=True 时同时抛出 UnknownAdError 立即退出脚本，保留现场便于分析扩展。
    """
    state = AdState(start_time=time.monotonic())
    rewarded = False
    last_sig: Optional[Tuple[Tuple[str, str], ...]] = None
    last_change_time = state.start_time

    while time.monotonic() - state.start_time < max_wait_sec:
        cur = _safe_app_current(d)
        pkg = cur.get("package", "")
        act = cur.get("activity", "")
        state.current_activity = act
        if pkg == "com.oplus.securitypermission":
            click_and_wait(d, key_name="back", post_delay=1.5)
            continue
        if pkg != PACKAGE_NAME:
            back_to_hello(d)
            continue
        if is_reward_dialog_showing(d):
            rewarded = True
            break
        if is_on_welfare_home(d) and (time.monotonic() - state.start_time > 3.0):
            return True

        nodes = parse_ui_nodes(d)
        app_nodes = [n for n in nodes if n["pkg"] != "com.android.systemui"]
        texts = [n["text"] for n in app_nodes if n["text"]]
        top_texts = [n["text"] for n in app_nodes if 0.0 <= n["cy"] <= 0.22 and n["text"]]
        elapsed = time.monotonic() - state.start_time
        if verbose:
            print(
                f"  [t={elapsed:.1f}s] {act.rsplit('.', 1)[-1]} | "
                f"top={top_texts[:5]} | body={' / '.join(texts[:10])[:120]}"
            )

        if is_reward_achieved(nodes, activity=act, elapsed_sec=elapsed):
            print("🎉 广告已达标，准备退出广告页...")
            rewarded = True
            break

        sig = _app_content_signature(nodes)
        if sig != last_sig:
            last_sig = sig
            last_change_time = time.monotonic()

        handled = False
        for handler in AD_HANDLERS:
            if handler(d, nodes, texts, top_texts, state):
                state.any_handled = True
                state.matched_handlers.append(handler.__name__)
                last_change_time = time.monotonic()
                handled = True
                break

        if not handled:
            # 没有任何策略命中，且非状态栏界面文本持续静止超过阈值（排除正在走秒的正常倒计时广告）
            if not state.any_handled and (time.monotonic() - last_change_time >= static_unhandled_sec):
                snap = save_unknown_ad_snapshot(d, "unclassified_static", state)
                if stop_on_unknown:
                    raise UnknownAdError(snap, "unclassified_static", cur)
                break
            time.sleep(2.5)

    # 等待超时仍未达标：保存未知广告现场
    if not rewarded and not is_reward_dialog_showing(d) and not is_on_welfare_home(d):
        cur = _safe_app_current(d)
        snap = save_unknown_ad_snapshot(d, "wait_timeout", state)
        if stop_on_unknown:
            raise UnknownAdError(snap, "wait_timeout", cur)

    # 关闭广告与翻倍领奖交替收敛（兼容 Sigmob 在广告页上层提前弹出领奖弹窗）
    for _ in range(3):
        if is_reward_dialog_showing(d):
            watch_double_ads(d, close_final=False)
        if not is_reward_dialog_showing(d) and not is_on_welfare_home(d):
            close_current_ad(d)
        else:
            break

    if is_reward_dialog_showing(d):
        watch_double_ads(d, close_final=False)

    exited = is_reward_dialog_showing(d) or is_on_welfare_home(d)
    if not exited:
        cur = _safe_app_current(d)
        snap = save_unknown_ad_snapshot(d, "close_failed", state)
        if stop_on_unknown:
            raise UnknownAdError(snap, "close_failed", cur)
    return exited


def run_video_ad_session(
    d,
    max_videos: int = 30,
    stop_on_unknown: bool = True,
    should_pause_for_home: Optional[Callable[[], bool]] = None,
    verbose: bool = False,
) -> int:
    """
    从当前已触发的第一条视频广告开始，循环观看、翻倍并点击弹窗「下一个视频 / 继续看」续播，
    直到达到上限、没有下一条、需要暂退主页（如定时领奖励到点）或回到奖励金主页；
    结束前自动关闭残留领奖弹窗。
    :return: 本轮完成的视频广告条数
    """
    completed = 0
    action_btn = d(resourceId=REWARD_ACTION_BTN)
    close_btn = d(resourceId=REWARD_CLOSE_BTN)

    for idx in range(1, max_videos + 1):
        print(f"\n🎬 正在处理第 {idx}/{max_videos} 条激励视频广告...")
        ok = handle_single_video_ad(d, stop_on_unknown=stop_on_unknown, verbose=verbose)
        if not ok:
            print("⚠️ 未能正常退出当前广告页，中止本轮看视频会话")
            break
        completed += 1

        if is_reward_dialog_showing(d):
            if idx < max_videos and should_pause_for_home is not None and should_pause_for_home():
                print("⏰ 检测到主页定时任务已就绪，关闭弹窗先回主页处理后再续播...")
                if close_btn.exists(timeout=2.0):
                    click_and_wait(d, ui_obj=close_btn, post_delay=1.5)
                break
            if idx < max_videos and action_btn.exists(timeout=2.0):
                print("▶️ 点击弹窗续播按钮（下一个视频 / 继续看）...")
                click_and_wait(d, ui_obj=action_btn, post_delay=5.0)
                continue
            if close_btn.exists(timeout=2.0):
                click_and_wait(d, ui_obj=close_btn, post_delay=1.5)
            break

        # 已回到奖励金主页，交回给调用方判断是否再次点击入口
        break

    return completed
