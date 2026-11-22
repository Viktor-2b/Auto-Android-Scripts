from core import connect_device, click_and_wait
from apps.hellobike.utils import back_to_hello, watch_double_ads

def flashback(d, pattern):
    """
    完成哈啰APP中的跳转后返回
    :param d: ui2设备对象
    :param pattern: 任务名称特征
    """
    task = d(textMatches=pattern)
    if not task.exists():
        return
    click_and_wait(d, ui_obj=task, post_delay=3.0)
    back_to_hello(d)
    click_and_wait(d, ui_obj=task)
    watch_double_ads(d)

if __name__ == "__main__":
    dev = connect_device()
    flashback(dev, pattern=".*百度地图.*")