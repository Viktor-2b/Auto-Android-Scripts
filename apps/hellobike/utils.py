import time
import uiautomator2 as u2
from core import click_and_wait, back_to_app, connect_device
from apps.hellobike.config import (
    PACKAGE_NAME,
    STORE_PACKAGE,
    REWARD_DIALOG_HOST,
    REWARD_DOUBLE_BTN,
    REWARD_CLOSE_BTN,
    WELFARE_PAGE_CONTAINER,
)

PERMISSION_PACKAGE = "com.oplus.securitypermission"
SYSTEM_UI_PACKAGES = ("com.android.launcher", "com.android.systemui")


def back_to_hello(d):
    """强停软件商店（无限重定向的跳转接收端），再检查偏离并拉回哈啰"""
    d.app_stop(STORE_PACKAGE)
    back_to_app(d, PACKAGE_NAME)


def leave_and_return(d, wait_sec: float = 3.0, force_recent: bool = True, already_waited: float = 0.0) -> None:
    """
    统一处理点击广告/任务后的跳转与返回逻辑：
    1. 若已真实跳到第三方 App：先切到多任务栏（recent）再立即强杀该第三方 App（避免先杀导致哈啰提前 onResume），
       在任务栏停留 wait_sec 秒（最少 3s）后拉回哈啰。
    2. 若未真实跳转（被系统授权弹窗拦截或仍在哈啰内）：
       - force_recent=True（激励视频需触发 onStop 计时）：切 recent 停留 wait_sec 秒再拉回；
       - force_recent=False（翻倍领奖/普通闪回不真跳即可领奖）：补足等待时间后直接 back 返回。
    """
    target_wait = max(3.0, float(wait_sec))
    cur_pkg = d.app_current().get("package", "")
    jumped_real_app = bool(cur_pkg) and cur_pkg not in (PACKAGE_NAME, PERMISSION_PACKAGE, *SYSTEM_UI_PACKAGES)

    if jumped_real_app:
        print(f"🛑 已真实跳转至 ({cur_pkg})，切任务栏后立刻后台强杀，停留 {target_wait:.1f}s 再回哈啰...")
        click_and_wait(d, key_name="recent", post_delay=0.6)
        d.app_stop(cur_pkg)
        d.app_stop(STORE_PACKAGE)
        time.sleep(target_wait)
        back_to_hello(d)
    elif force_recent:
        print(f"⏸️ 未真跳转 ({cur_pkg})，切任务栏停留 {target_wait:.1f}s 触发后台计时后回哈啰...")
        click_and_wait(d, key_name="recent", post_delay=target_wait)
        back_to_hello(d)
    else:
        remain = max(0.0, target_wait - float(already_waited))
        if remain > 0:
            time.sleep(remain)
        click_and_wait(d, key_name="back", post_delay=1.5)
        back_to_hello(d)


def watch_double_ads(d, max_rounds: int = 15, close_final: bool = True):
    """
    点击翻倍广告直到弹窗不再出现；close_final=True 时顺手关闭最终领奖弹窗，
    close_final=False 时保留最终弹窗供调用方点击「下一个视频 / 继续看」。
    """
    double_btn = d(resourceId=REWARD_DOUBLE_BTN)
    dialog_host = d(resourceId=REWARD_DIALOG_HOST)
    welfare_page = d(resourceId=WELFARE_PAGE_CONTAINER)

    for _ in range(max_rounds):
        if not double_btn.exists(timeout=3.0):
            break
        try:
            click_and_wait(d, double_btn, post_delay=1.5)
        except (u2.exceptions.UiObjectNotFoundError, u2.exceptions.RPCUnknownError) as e:
            print(f"⚠️ 翻倍按钮瞬态消失，跳过本次点击: {e}")
            time.sleep(1.0)
            continue
        leave_and_return(d, wait_sec=3.0, force_recent=False, already_waited=1.5)
        if d(textMatches=".*Edge.*").exists():
            click_and_wait(d, key_name="back", post_delay=1.5)
            back_to_hello(d)
        elif (
            not dialog_host.exists()
            and not welfare_page.exists()
            and not d(text="领取明细").exists()
        ):
            # 若底层露出视频/插屏广告 Activity（如 Sigmob 提前弹窗），交给广告引擎关闭，避免误点
            act = d.app_current().get("activity", "")
            if any(k in act for k in ("AdActivity", "ADActivity", "Stub_Standard", "InterstitialView", "RewardProxyActivity")):
                break
            try:
                if d(className="android.widget.ImageView", clickable=True).exists():
                    click_and_wait(d, ui_obj=d(className="android.widget.ImageView", clickable=True), post_delay=1.5)
                else:
                    click_and_wait(d, key_name="back", post_delay=1.5)
            except (u2.exceptions.UiObjectNotFoundError, u2.exceptions.RPCUnknownError):
                click_and_wait(d, key_name="back", post_delay=1.5)
            back_to_hello(d)

    if close_final and d(resourceId=REWARD_CLOSE_BTN).exists(timeout=2.0):
        try:
            click_and_wait(d, ui_obj=d(resourceId=REWARD_CLOSE_BTN), post_delay=1.5)
        except (u2.exceptions.UiObjectNotFoundError, u2.exceptions.RPCUnknownError):
            pass

if __name__ == "__main__":
    dev = connect_device()
    watch_double_ads(dev)