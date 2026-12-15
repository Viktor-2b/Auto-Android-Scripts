from core import connect_device, click_and_wait
from apps.hellobike.config import PACKAGE_NAME, REWARD_DIALOG_HOST
from apps.hellobike.utils import leave_and_return, watch_double_ads

ACTIONABLE_BTN_PATTERN = r"领任务|去完成|领奖励|去领取|去.*"


def flashback(d, pattern, max_steps: int = 3):
    """
    完成哈啰APP中的跳转后返回 / 直接领奖任务（如定时领奖励、百度地图、同程、飞猪等）。
    优先检测右侧按钮是否可操作（跳过“明日来”/“已完成”/倒计时），实际点击左侧标题避开右下角悬浮宝箱遮挡。
    :param d: ui2设备对象
    :param pattern: 任务名称特征正则
    :param max_steps: 最大状态流转步数（领任务 -> 去完成 -> 领奖励）
    """
    task = d(textMatches=pattern)
    if not task.exists():
        return

    for _ in range(max_steps):
        if not task.exists(timeout=2.0):
            return

        claim_btn = task.sibling(text="领奖励")
        action_btn = task.sibling(textMatches=ACTIONABLE_BTN_PATTERN)

        if claim_btn.exists():
            # 点击任务标题本身，避免右侧按钮被悬浮宝箱遮挡
            click_and_wait(d, ui_obj=task, post_delay=2.0)
            watch_double_ads(d)
            return

        if not action_btn.exists():
            return

        click_and_wait(d, ui_obj=task, post_delay=1.5)

        # 若直接弹出领奖弹窗则直接走翻倍领奖
        if d(resourceId=REWARD_DIALOG_HOST).exists(timeout=1.5):
            watch_double_ads(d)
            return

        cur = d.app_current()
        pkg = cur.get("package", "")
        act = cur.get("activity", "")

        if pkg != PACKAGE_NAME:
            leave_and_return(d, wait_sec=3.0, force_recent=False, already_waited=1.5)
        elif "WebThirdHttpActivity" in act:
            click_and_wait(d, key_name="back", post_delay=1.5)


if __name__ == "__main__":
    dev = connect_device()
    flashback(dev, pattern=".*百度地图.*")