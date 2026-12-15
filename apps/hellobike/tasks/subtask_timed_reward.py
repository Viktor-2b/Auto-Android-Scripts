import re
import time
from typing import Optional

from core import connect_device
from apps.hellobike.tasks.subtask_flashback import flashback


class TimedRewardTracker:
    """
    跟踪「定时领奖励」的倒计时状态（如每 5 分钟 / 10 分钟 / 20 分钟可领一次）。
    在执行「看视频赚奖励金」「悬浮百宝箱」等耗时较长的任务期间，
    可结合 run_video_ad_session 的 should_pause_for_home 回调，
    在倒计时归零时于当前视频结束后顺滑切回主页领取，再自动续播剩余任务。
    """

    def __init__(self, default_interval_sec: float = 20 * 60, buffer_sec: float = 8.0):
        self.default_interval_sec = float(default_interval_sec)
        self.buffer_sec = float(buffer_sec)
        self.next_check_at: float = 0.0
        self.exhausted: bool = False
        self.claim_count: int = 0

    def is_due(self) -> bool:
        return (not self.exhausted) and (time.monotonic() >= self.next_check_at)

    def _read_status_text(self, d) -> Optional[str]:
        task = d(text="定时领奖励")
        if not task.exists():
            return None
        for pat in (r"^领奖励$", r"^\d{1,2}:\d{2}$", r"^(明日来|已完成)$"):
            btn = task.sibling(textMatches=pat)
            if btn.exists():
                return btn.get_text().strip()
        return None

    def sync_next_check_from_ui(self, d) -> None:
        status = self._read_status_text(d)
        if status is None:
            return
        if status in ("明日来", "已完成"):
            self.exhausted = True
            print("ℹ️ 【定时领奖励】今日已领完（明日来），后续不再检查")
            return
        if status == "领奖励":
            self.next_check_at = 0.0
            return
        m = re.match(r"^(\d{1,2}):(\d{2})$", status)
        if m:
            remain_sec = int(m.group(1)) * 60 + int(m.group(2))
            self.next_check_at = time.monotonic() + remain_sec + self.buffer_sec
            print(f"⏱️ 【定时领奖励】当前倒计时 {status}，约 {remain_sec + int(self.buffer_sec)}s 后再领")
        else:
            self.next_check_at = time.monotonic() + self.default_interval_sec

    def try_claim_if_due(self, d, force: bool = False) -> bool:
        """在奖励金首页顶部检查「定时领奖励」：若已就绪则领取并刷新下次检查时间。"""
        if self.exhausted:
            return False
        if not force and not self.is_due():
            return False

        task = d(text="定时领奖励")
        if not task.exists():
            return False

        status = self._read_status_text(d)
        if status == "00:00":
            time.sleep(1.5)
            status = self._read_status_text(d) or status
        if status in ("领奖励", "00:00"):
            print("⏰ 【定时领奖励】已就绪，开始领取并翻倍...")
            flashback(d, ".*定时领奖励.*")
            self.claim_count += 1
            self.sync_next_check_from_ui(d)
            if not self.exhausted and self.next_check_at <= time.monotonic():
                self.next_check_at = time.monotonic() + self.default_interval_sec
            return True

        self.sync_next_check_from_ui(d)
        return False


def claim_timed_reward(d) -> bool:
    """单次检查并领取当前就绪的「定时领奖励」。"""
    return TimedRewardTracker().try_claim_if_due(d, force=True)


if __name__ == "__main__":
    dev = connect_device()
    claim_timed_reward(dev)
