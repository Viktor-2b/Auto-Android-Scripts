import sys
from pathlib import Path

# 确保脚本无论在 IDE 中还是在命令行子目录独立运行，都能正确检索到项目根目录
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from core import connect_device, restart_app, click_and_wait, scroll_by_ratio
from apps.hellobike.config import (
    PACKAGE_NAME,
    CLOSE_BTN,
    ACTION_DIALOG_CLOSE_BTN,
    WELFARE_PAGE_CONTAINER,
)
from apps.hellobike.tasks.subtask_sign_in import sign_in
from apps.hellobike.tasks.subtask_timed_reward import TimedRewardTracker
from apps.hellobike.tasks.subtask_flashback import flashback
from apps.hellobike.tasks.subtask_browse_weibo import browse_weibo
from apps.hellobike.tasks.subtask_watch_ads import watch_ads
from apps.hellobike.tasks.subtask_treasure_box import TreasureBoxTracker
from apps.hellobike.tasks.subtask_redpacket import grab_redpacket
from apps.hellobike.tasks.subtask_limited_ad import limited_ad


def handle_hello_popups(d):
    """
    处理哈啰单车首页的各类拦截弹窗
    :param d: ui2设备对象
    """
    click_and_wait(d, ui_obj=d(resourceId=CLOSE_BTN))
    click_and_wait(d, ui_obj=d(resourceId=ACTION_DIALOG_CLOSE_BTN))
    click_and_wait(d, ui_obj=d(text="取消"))


def entry_from_app(d):
    restart_app(d, PACKAGE_NAME)
    handle_hello_popups(d)
    click_and_wait(d, ui_obj=d(text="我的"))
    click_and_wait(d, ui_obj=d(text="奖励金"), post_delay=3.0)


def _scroll_to_task_section(d, max_scrolls: int = 5):
    """
    温和下滑至「做任务赚奖励金 / 还有X个任务」区域。
    哈啰奖励金页滚入底部「奖励金兑好物」后 WebView 无障碍树会变空，
    若检测到容器丢失则自动轻微回滑恢复节点树。
    """
    for _ in range(max_scrolls):
        if d(textMatches="还有.*个任务").exists() or d(text="做任务赚奖励金").exists():
            return True
        scroll_by_ratio(d, dy_ratio=-0.30, post_delay=1.2)
        if not d(resourceId=WELFARE_PAGE_CONTAINER).exists():
            # 滚过头导致 WebView 无障碍节点树变空，往回轻滑恢复
            for _ in range(3):
                scroll_by_ratio(d, dy_ratio=0.18, start_y=0.30, post_delay=1.0)
                if d(resourceId=WELFARE_PAGE_CONTAINER).exists():
                    break
            return d(textMatches="还有.*个任务").exists() or d(text="做任务赚奖励金").exists()
    return d(textMatches="还有.*个任务").exists() or d(text="做任务赚奖励金").exists()


def _scroll_to_top(d, max_scrolls: int = 5):
    """滑回奖励金主页顶部（限时薅羊毛可见）。"""
    for _ in range(max_scrolls):
        if d(text="限时薅羊毛").exists():
            return True
        scroll_by_ratio(d, dy_ratio=0.45, start_y=0.25, post_delay=1.0)
    return d(text="限时薅羊毛").exists()


def run_daily(d):
    """
    哈啰日常任务全流程
    """
    entry_from_app(d)

    sign_in(d)

    timed_tracker = TimedRewardTracker(default_interval_sec=20 * 60)
    treasure_tracker = TreasureBoxTracker(max_total_videos=10)

    # 限时薅羊毛（定时领奖励与百宝箱均按页面真实倒计时自动穿插；低收益的「观看10秒广告」放最后）
    timed_tracker.try_claim_if_due(d, force=True)
    treasure_tracker.sync_next_check_from_ui(d)
    grab_redpacket(d)
    browse_weibo(d)
    flashback(d, ".*百度地图.*")

    # 看视频赚奖励金 + 右下角悬浮百宝箱（期间任一倒计时归零，会自动回主页顺手领取再续播）
    watch_ads(d, timed_tracker=timed_tracker, treasure_tracker=treasure_tracker)
    treasure_tracker.try_claim_if_due(d, force=True, timed_tracker=timed_tracker)

    # 滚动至下方「做任务赚奖励金」区（保持 WebView 无障碍树可见）
    if _scroll_to_task_section(d):
        expand_btn = d(textMatches="还有.*个任务")
        if expand_btn.exists():
            click_and_wait(d, ui_obj=expand_btn, post_delay=1.5)
        browse_weibo(d)
        flashback(d, ".*同程.*")
        flashback(d, ".*飞猪.*")

    # 滑回顶部：顺手再检查一次定时领奖励与百宝箱，并把低收益的「观看10秒广告」放最后执行
    if _scroll_to_top(d):
        timed_tracker.try_claim_if_due(d)
        treasure_tracker.try_claim_if_due(d, timed_tracker=timed_tracker)
        limited_ad(d)


if __name__ == "__main__":
    dev = connect_device()
    run_daily(dev)
