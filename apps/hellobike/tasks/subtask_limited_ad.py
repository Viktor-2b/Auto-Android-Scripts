from core import connect_device, click_and_wait
from apps.hellobike.utils import back_to_hello, watch_double_ads


def limited_ad(d):
    """
    完成哈啰APP中的显示观看广告
    :param d: ui2设备对象
    """
    click_and_wait(d, ui_obj=d(text="观看10秒广告领奖励金").right(textMatches="领任务|去浏览"))
    click_and_wait(d, ui_obj=d(text="去浏览"), post_delay=10.0)
    back_to_hello(d)
    watch_double_ads(d)

if __name__ == "__main__":
    dev = connect_device()
    limited_ad(dev)