import re
import time
from typing import Optional

from core import connect_device, click_and_wait
from apps.hellobike.ad_engine import (
    is_on_welfare_home,
    is_reward_dialog_showing,
    run_video_ad_session,
)
from apps.hellobike.config import TREASURE_BOX_FLOAT
from apps.hellobike.utils import watch_double_ads


def _select_treasure_video_option(d) -> bool:
    """
    在「请选择宝箱奖励」弹窗中优先选择看视频领大额奖励的按钮（如「选13奖励金」）。
    :return: 成功点击看视频选项返回 True，否则返回 False
    """
    if d(text="看视频领").wait(timeout=3.0):
        video_opt = d(text="看视频领").down(textMatches=r"选\d+奖励金")
        if video_opt.exists():
            print(f"🎁 选择百宝箱视频奖励: {video_opt.get_text()}")
            click_and_wait(d, ui_obj=video_opt, post_delay=5.0)
            return True

    fallback = d(textMatches=r"看视频最高再领.*|选\d+奖励金")
    if fallback.count > 0:
        target = fallback[fallback.count - 1]
        print(f"🎁 选择百宝箱兜底按钮: {target.get_text()}")
        click_and_wait(d, ui_obj=target, post_delay=5.0)
        return True

    return False


def _close_treasure_popup_if_present(d) -> None:
    """关闭残留的百宝箱弹窗（如「累计获得宝箱奖励 / 请选择宝箱奖励」），确保回到干净的主页。"""
    close_popup = d(textMatches=".*close_popup.*")
    if close_popup.exists(timeout=1.5):
        click_and_wait(d, ui_obj=close_popup, post_delay=1.5)


def treasure_box(
    d,
    max_videos: int = 10,
    stop_on_unknown: bool = True,
    timed_tracker=None,
    verbose: bool = False,
) -> int:
    """
    完成哈啰奖励金页面右下角悬浮「百宝箱」看视频领奖励任务。
    百宝箱支持“今日宝箱无限领”，因此通过 max_videos 控制单次最多观看条数。
    若传入 timed_tracker，在倒计时就绪时会自动暂退主页领取「定时领奖励」再继续观看。
    :param d: ui2设备对象
    :param max_videos: 单次运行最多观看宝箱视频条数（默认 10）
    :param stop_on_unknown: 遇到未分类/无法关闭的新广告时，保存现场后是否立即抛出 UnknownAdError 退出脚本
    :param timed_tracker: 可选的 TimedRewardTracker 实例
    :param verbose: 调试时打印每轮 UI 摘要
    :return: 本轮完成的宝箱视频轮数
    """
    box = d(resourceId=TREASURE_BOX_FLOAT)
    if not box.exists(timeout=2.0):
        print("ℹ️ 未检测到右下角悬浮百宝箱，跳过")
        return 0

    remaining = max_videos
    while remaining > 0:
        _close_treasure_popup_if_present(d)
        if timed_tracker is not None:
            timed_tracker.try_claim_if_due(d)

        if not box.exists(timeout=2.0):
            break

        print(f"🎁 点击右下角悬浮百宝箱（剩余配额 {remaining}）...")
        click_and_wait(d, ui_obj=box, post_delay=2.0)

        # 情况 1：直接弹出领奖/翻倍弹窗（无需先选视频）
        if is_reward_dialog_showing(d):
            watch_double_ads(d)
            remaining -= 1
            continue

        # 情况 2：弹出「请选择宝箱奖励」或「累计获得宝箱奖励 / 看视频最高再领...」弹窗
        if not _select_treasure_video_option(d):
            _close_treasure_popup_if_present(d)
            print("ℹ️ 未检测到百宝箱可看视频选项（可能已领完或冷却中），结束百宝箱任务")
            break

        # 点击视频选项后若直接出领奖弹窗则走翻倍，否则进入激励视频循环
        if is_reward_dialog_showing(d):
            watch_double_ads(d)
            remaining -= 1
            continue

        if is_on_welfare_home(d):
            print("ℹ️ 点击百宝箱视频按钮未进入广告页，结束百宝箱任务")
            break

        watched = run_video_ad_session(
            d,
            max_videos=remaining,
            stop_on_unknown=stop_on_unknown,
            should_pause_for_home=(timed_tracker.is_due if timed_tracker is not None else None),
            verbose=verbose,
        )
        if watched <= 0:
            break
        remaining -= watched

    _close_treasure_popup_if_present(d)
    if timed_tracker is not None:
        timed_tracker.try_claim_if_due(d)
    completed = max_videos - remaining
    print(f"✅ 【悬浮百宝箱】本轮共完成 {completed} 轮")
    return completed


class TreasureBoxTracker:
    """
    跟踪右下角悬浮「百宝箱」的冷却倒计时（与 TimedRewardTracker 同模式）。
    冷却时悬浮图标下显示「MM:SS后领」（如 01:12后领），就绪时消失并显示「点击领最高5000」。
    在执行「看视频赚奖励金」等耗时任务期间，可于倒计时归零时自动切回主页开启新一轮宝箱，
    并通过 max_total_videos 限制总领取次数，避免“今日宝箱无限领”死循环。
    """

    def __init__(
        self,
        max_total_videos: int = 10,
        default_interval_sec: float = 3 * 60,
        buffer_sec: float = 5.0,
    ):
        self.max_total_videos = int(max_total_videos)
        self.default_interval_sec = float(default_interval_sec)
        self.buffer_sec = float(buffer_sec)
        self.next_check_at: float = 0.0
        self.videos_done: int = 0
        self.exhausted: bool = False

    def remaining_quota(self) -> int:
        return max(0, self.max_total_videos - self.videos_done)

    def is_due(self) -> bool:
        return (
            not self.exhausted
            and self.remaining_quota() > 0
            and time.monotonic() >= self.next_check_at
        )

    def _read_cooldown_sec(self, d) -> Optional[int]:
        """读取悬浮百宝箱冷却秒数：未见图标返回 None，就绪返回 0，冷却中返回剩余秒数。"""
        box = d(resourceId=TREASURE_BOX_FLOAT)
        if not box.exists():
            return None
        cd_node = d(textMatches=r"^\d{1,2}:\d{2}后领$")
        if cd_node.exists():
            m = re.match(r"^(\d{1,2}):(\d{2})后领$", cd_node.get_text().strip())
            if m:
                return int(m.group(1)) * 60 + int(m.group(2))
        return 0

    def sync_next_check_from_ui(self, d) -> None:
        remain = self._read_cooldown_sec(d)
        if remain is None:
            return
        if remain <= 0:
            self.next_check_at = 0.0
        else:
            self.next_check_at = time.monotonic() + remain + self.buffer_sec
            mins, secs = divmod(remain, 60)
            print(f"⏱️ 【悬浮百宝箱】当前冷却 {mins:02d}:{secs:02d}，约 {remain + int(self.buffer_sec)}s 后再领")

    def try_claim_if_due(
        self,
        d,
        force: bool = False,
        timed_tracker=None,
        max_batch: int = 5,
        stop_on_unknown: bool = True,
        verbose: bool = False,
    ) -> int:
        """在奖励金主页检查百宝箱：若冷却归零且仍有配额，则领取一轮并刷新下次冷却时间。"""
        if self.exhausted or self.remaining_quota() <= 0:
            return 0
        if not force and not self.is_due():
            return 0

        _close_treasure_popup_if_present(d)
        remain = self._read_cooldown_sec(d)
        if remain is None:
            return 0
        if remain > 0:
            self.sync_next_check_from_ui(d)
            return 0

        batch_limit = min(max_batch, self.remaining_quota())
        print(f"🎁 【悬浮百宝箱】冷却已就绪，开始领取（本次上限 {batch_limit}，总剩余配额 {self.remaining_quota()}）...")
        watched = treasure_box(
            d,
            max_videos=batch_limit,
            stop_on_unknown=stop_on_unknown,
            timed_tracker=timed_tracker,
            verbose=verbose,
        )
        self.videos_done += watched
        if self.remaining_quota() <= 0:
            self.exhausted = True
            return watched

        self.sync_next_check_from_ui(d)
        # 若刚领完或暂无广告填充且界面未显示倒计时，则按默认冷却稍后再试，避免高频空点
        if self.next_check_at <= time.monotonic():
            self.next_check_at = time.monotonic() + self.default_interval_sec
        return watched


if __name__ == "__main__":
    dev = connect_device()
    treasure_box(dev)
