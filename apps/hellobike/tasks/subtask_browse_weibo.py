import time
from core import connect_device, click_and_wait, scroll_by_ratio
from apps.hellobike.utils import back_to_hello, watch_double_ads


def browse_weibo(d):
    """
    完成哈啰APP中的微博浏览任务（需实际跳转微博滑动浏览后返回领奖）。
    若触发系统跳转授权弹窗，选择“仅本次允许”以保持全局不授权跳转策略。
    :param d: ui2设备对象
    """
    task = d(textMatches=".*微博.*")
    if not task.exists():
        return

    # 如果已经是可领奖状态，直接点击左侧标题领奖（避开悬浮宝箱遮挡）
    if task.sibling(text="领奖励").exists():
        click_and_wait(d, ui_obj=task, post_delay=2.0)
        watch_double_ads(d)
        return

    if not task.sibling(textMatches=r"领任务|去微博|去完成|去.*").exists():
        return

    click_and_wait(d, ui_obj=task, post_delay=3.0)

    allow_once = d(text="仅本次允许")
    if allow_once.exists(timeout=4.0):
        click_and_wait(d, ui_obj=allow_once, post_delay=6.0)
    else:
        time.sleep(5.0)

    scroll_by_ratio(d, dy_ratio=-0.5, post_delay=1.5, repeat_times=5)
    back_to_hello(d)

    # 关闭可能存在的中转页（WebThirdHttpActivity）回到奖励金主页
    if "WebThirdHttpActivity" in d.app_current().get("activity", ""):
        click_and_wait(d, key_name="back", post_delay=2.0)

    if task.exists(timeout=3.0) and task.sibling(text="领奖励").exists():
        click_and_wait(d, ui_obj=task, post_delay=2.0)
        watch_double_ads(d)


if __name__ == "__main__":
    dev = connect_device()
    browse_weibo(dev)