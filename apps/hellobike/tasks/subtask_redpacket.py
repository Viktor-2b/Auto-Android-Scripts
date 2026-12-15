from core import connect_device, click_and_wait
from apps.hellobike.config import REWARD_DIALOG_HOST, WELFARE_PAGE_CONTAINER
from apps.hellobike.utils import watch_double_ads


def grab_redpacket(d, max_rounds: int = 10):
    """
    完成哈啰APP中的限时白拿红包（红包雨），并用继续领重复领取。
    按钮为“明日来”或无可执行状态时自动跳过，避免误按返回退出奖励金页面。
    :param d: ui2设备对象
    :param max_rounds: 防止死循环的最大继续领取次数
    """
    task = d(textMatches=".*白拿红包.*")
    if not task.exists():
        return
    if not task.sibling(textMatches=r"领任务|去完成|领奖励|去领取").exists():
        print("ℹ️ 【限时白拿红包】当前不可领取（如“明日来”），自动跳过")
        return

    click_and_wait(d, ui_obj=task, post_delay=2.0)

    # 等待首轮红包雨倒计时结束并弹出领奖弹窗
    d(resourceId=REWARD_DIALOG_HOST).wait(timeout=15.0)
    watch_double_ads(d)

    continue_btn = d(textMatches="继续领.*")
    for _ in range(max_rounds):
        if not continue_btn.exists(timeout=2.0):
            break
        click_and_wait(d, ui_obj=continue_btn, post_delay=2.0)
        d(resourceId=REWARD_DIALOG_HOST).wait(timeout=15.0)
        watch_double_ads(d)

    # 仅在仍处于红包雨子页时返回奖励金主页
    if not d(resourceId=WELFARE_PAGE_CONTAINER).exists(timeout=1.5):
        click_and_wait(d, key_name="back", post_delay=1.5)


if __name__ == "__main__":
    dev = connect_device()
    grab_redpacket(dev)