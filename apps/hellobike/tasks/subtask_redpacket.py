from core import connect_device, click_and_wait
from apps.hellobike.tasks.subtask_flashback import flashback
from apps.hellobike.utils import watch_double_ads

def grab_redpacket(d):
    """
    完成哈啰APP中的白拿红包（红包雨），并用继续领重复领取
    :param d: ui2设备对象
    """
    if not d(textMatches=".*白拿红包.*").exists():
        return
    flashback(d, ".*白拿红包.*")

    continue_btn = d(textMatches="继续领.*")
    while continue_btn.exists():
        click_and_wait(d, ui_obj=continue_btn, post_delay=8.0)
        watch_double_ads(d)
    click_and_wait(d, key_name="back")

if __name__ == "__main__":
    dev = connect_device()
    grab_redpacket(dev)