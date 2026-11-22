from core import connect_device, click_and_wait, scroll_by_ratio
from apps.hellobike.utils import back_to_hello, watch_double_ads

def browse_weibo(d):
    """
    完成哈啰APP中的微博浏览
    :param d: ui2设备对象
    """
    task = d(textMatches=".*微博.*")
    if not task.exists():
        return
    click_and_wait(d, ui_obj=task, post_delay=8.0)
    scroll_by_ratio(d, dy_ratio=-0.5,repeat_times=5)
    back_to_hello(d)
    click_and_wait(d,key_name="back")
    click_and_wait(d, ui_obj=task)
    watch_double_ads(d)

if __name__ == "__main__":
    dev = connect_device()
    browse_weibo(dev)