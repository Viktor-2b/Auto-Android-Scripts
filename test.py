from core import connect_device, click_and_wait
from apps.hellobike.utils import back_to_hello, watch_double_ads

def watch_ads(d):
    """
    完成哈啰APP中的观看广告
    :param d: ui2设备对象
    """
    task = d(text="看视频")
    while task.exists():
        click_and_wait(d, ui_obj=task, post_delay=5.0)
        speed_up_btn = d(textMatches="我要加速|我要更快拿奖")
        open_up_btn = d(textMatches="立即打开|查看详情")
        return_btn = d(textMatches=".*跳过.*")
        close_text = d(textMatches=".*恭喜获得奖励.*")
        # 完成任务
        if speed_up_btn.exists(timeout=8.0):
            click_and_wait(d, ui_obj=speed_up_btn, post_delay=3.0)
            click_and_wait(d, key_name="recent", post_delay=15.0)
            back_to_hello(d)
        elif open_up_btn.exists(timeout=8.0):
            click_and_wait(d, ui_obj=open_up_btn, post_delay=3.0)
            click_and_wait(d, key_name="back")
            back_to_hello(d)

        # 回去领奖励
        if return_btn.exists():
            click_and_wait(d, ui_obj=return_btn)
        elif close_text.exists():
            click_and_wait(d, ui_obj=close_text.right(className="android.widget.ImageView"))
        else:
            click_and_wait(d, ui_obj=d(className="android.widget.ImageView"))
            click_and_wait(d, pos=(0.92, 0.12))

        watch_double_ads(d)

if __name__ == "__main__":
    d = connect_device()
    return_btn = d(textMatches=".*继续完成.*")
    click_and_wait(d, ui_obj=return_btn)