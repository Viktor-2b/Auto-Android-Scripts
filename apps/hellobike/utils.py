from core import click_and_wait, back_to_app, connect_device
from apps.hellobike.config import PACKAGE_NAME, STORE_PACKAGE, REWARD_DOUBLE_BTN, REWARD_CLOSE_BTN


def back_to_hello(d):
    """强停软件商店（无限重定向的跳转接收端），再检查偏离并拉回哈啰"""
    d.app_stop(STORE_PACKAGE)
    back_to_app(d, PACKAGE_NAME)


def watch_double_ads(d):
    """点击翻倍广告直到弹窗不再出现，最后关闭领奖弹窗"""
    double_btn = d(resourceId=REWARD_DOUBLE_BTN)
    while double_btn.exists(timeout=3.0):
        click_and_wait(d, double_btn, post_delay=3.0)
        click_and_wait(d, key_name="back")
        back_to_hello(d)
        if d(textMatches=".*Edge.*").exists():
            click_and_wait(d, key_name="back")
        elif d(className="android.widget.ImageView", clickable=True).exists():
            click_and_wait(d, ui_obj=d(className="android.widget.ImageView", clickable=True))
        back_to_hello(d)
    click_and_wait(d, ui_obj=d(resourceId=REWARD_CLOSE_BTN))

if __name__ == "__main__":
    dev = connect_device()
    watch_double_ads(dev)