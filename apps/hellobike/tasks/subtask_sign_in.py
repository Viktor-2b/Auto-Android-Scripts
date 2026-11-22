from core import connect_device, click_and_wait
from apps.hellobike.config import PACKAGE_NAME as pkg, CLOSE_BTN
from apps.hellobike.utils import back_to_hello


def sign_in(d):
    """
    完成哈啰APP中的日常签到
    :param d: ui2设备对象
    """
    sign_in_btn = d(resourceId=f"{pkg}:id/tvSignInClickWithAds")

    if not sign_in_btn.exists():
        click_and_wait(d, ui_obj=d(textMatches=".*签到.*"))
    click_and_wait(d, ui_obj=sign_in_btn, post_delay=3.0)
    back_to_hello(d)
    if sign_in_btn.exists():
        click_and_wait(d, ui_obj=sign_in_btn, post_delay=3.0)
        back_to_hello(d)
    click_and_wait(d, ui_obj=d(resourceId=CLOSE_BTN))


if __name__ == "__main__":
    dev = connect_device()
    sign_in(dev)