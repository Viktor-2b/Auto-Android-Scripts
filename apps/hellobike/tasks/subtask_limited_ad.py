import time

from core import connect_device, click_and_wait
from apps.hellobike.config import PACKAGE_NAME, REWARD_DIALOG_HOST, WELFARE_PAGE_CONTAINER
from apps.hellobike.utils import back_to_hello, leave_and_return, watch_double_ads


def limited_ad(d, max_rounds: int = 3):
    """
    完成哈啰奖励金页面的「观看10秒广告领奖励金」任务（奖励较低，在 main.py 中排在最后执行）。
    :param d: ui2设备对象
    :param max_rounds: 最多尝试轮数（防止异常死循环）
    """
    actionable_pat = "领任务|去浏览|去完成|领奖励"
    dialog_host = d(resourceId=REWARD_DIALOG_HOST)
    welfare_page = d(resourceId=WELFARE_PAGE_CONTAINER)

    for _ in range(max_rounds):
        title = d(text="观看10秒广告领奖励金")
        if not title.exists(timeout=2.0):
            break
        btn = title.sibling(textMatches=actionable_pat)
        if not btn.exists():
            print("ℹ️ 【观看10秒广告领奖励金】当前无可执行按钮，跳过")
            break

        status = btn.get_text().strip()
        print(f"⏱️ 执行【观看10秒广告领奖励金】（当前状态: {status}）...")
        # 点击左侧任务标题避免与右下角悬浮百宝箱重叠
        click_and_wait(d, ui_obj=title, post_delay=2.0)

        # 若为「领任务」，点击后列表按钮可能变为「去浏览」，再点一次进入弹窗或跳转
        if status == "领任务" and welfare_page.exists() and title.sibling(textMatches="去浏览|去完成|领奖励").exists():
            click_and_wait(d, ui_obj=title, post_delay=2.0)

        # 若弹出中间确认弹窗（如「即梦AI / 去浏览」），点击弹窗内的「去浏览」
        if d.app_current().get("package") == PACKAGE_NAME and not dialog_host.exists():
            modal_btn = d(text="去浏览")
            if not welfare_page.exists() and modal_btn.exists(timeout=2.0):
                click_and_wait(d, ui_obj=modal_btn, post_delay=2.0)

        if not dialog_host.exists():
            if d.app_current().get("package") != PACKAGE_NAME or not welfare_page.exists():
                leave_and_return(d, wait_sec=11.0, force_recent=True, already_waited=2.0)

        dialog_host.wait(timeout=4.0)
        if dialog_host.exists():
            watch_double_ads(d)
        elif d.app_current().get("package") != PACKAGE_NAME:
            back_to_hello(d)
        time.sleep(1.0)


if __name__ == "__main__":
    dev = connect_device()
    limited_ad(dev)
