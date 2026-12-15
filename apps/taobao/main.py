import re
import sys
from pathlib import Path
import numpy as np
from PIL import ImageOps
from rapidocr_onnxruntime import RapidOCR

# 确保脚本无论在 IDE 中还是在命令行子目录独立运行，都能正确检索到项目根目录
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from core import *
from apps.taobao.config import PACKAGE_NAME, VIP_NAME


def verify_pay_price(d, expected_price: str = "0.01", crop_ratio=(0.04, 0.920, 0.96, 0.960)) -> bool:
    """
    截取底部付款按钮区域并 OCR 校验金额是否为 expected_price。
    """
    ocr = RapidOCR()
    rgb_img = d.screenshot().convert("RGB")
    w, h = rgb_img.size
    crop_img = rgb_img.crop((int(w * crop_ratio[0]), int(h * crop_ratio[1]), int(w * crop_ratio[2]), int(h * crop_ratio[3])))
    padded_img = ImageOps.expand(crop_img, border=40, fill=crop_img.getpixel((10, 10)))

    result, _ = ocr(np.array(padded_img))
    items = sorted(result or [], key=lambda it: it[0][0][0])
    compact = re.sub(r"\s+", "", "".join(it[1] for it in items))
    numbers = re.findall(r"\d+(?:\.\d+)?", compact)
    print(f"🔎 付款按钮 OCR: {compact!r}, 金额={numbers}")
    return numbers == [expected_price]


def handle_expired_savings_card(d) -> bool:
    """
    若省钱卡已过期：仅当存在「免费收下」时领取，否则退回首页跳过。
    """
    if not d(resourceId="openCardBtnId").exists(timeout=1.5):
        return True
    if click_and_wait(d, d(text="免费收下"), timeout=2.0, post_delay=4.0):
        return True
    print("⚠️ 省钱卡已过期且非免费领卡，跳过今日省钱卡任务")
    click_and_wait(d, key_name="back")
    return False


def get_taobao_gold_coins(d):
    click_and_wait(d, d(description="领淘金币"))
    click_and_wait(d, d(text="签到领金币"))
    click_and_wait(d, key_name="back")
    click_and_wait(d, d(description="首页"))


def switch_taobao_account(d):
    click_and_wait(d, d(description="我的淘宝"))
    click_and_wait(d, d(description="设置"))
    click_and_wait(d, d(description="切换账号"))
    click_and_wait(d, d(text="切换"))


def buy_88vip_daily_item(d):
    click_and_wait(d, d(description="收藏"))
    click_and_wait(d, pos=(0.208, 0.280))  # 收藏商品
    click_and_wait(d, d(resourceId="com.taobao.taobao:id/ll_tt_detail_bottom_bar").child(textMatches=r".*购买.*"))
    click_and_wait(d, pos=(0.635, 0.339))  # 88VIP2元红包
    click_and_wait(d, pos=(0.861, 0.318))  # 立即使用
    if verify_pay_price(d):
        click_and_wait(d, pos=(0.521, 0.933))  # 先用后付
        click_and_wait(d, pos=(0.822, 0.374))  # 领淘金币
        click_and_wait(d, d(text="签到领金币"))
        click_and_wait(d, key_name="back", repeat_times=4)
    else:
        click_and_wait(d, key_name="back", repeat_times=3)


def buy_savings_card_daily_item(d, target_count=5, max_scrolls=30):
    """
    淘宝省钱卡：自动处理过期免费领卡，领取满2.01减2并下单
    """
    click_and_wait(d, d(description="省钱卡"), post_delay=5.0)
    if not handle_expired_savings_card(d):
        return

    # 优先检查「满2.01可用」红包：已领（去使用）则直接退回购买，未领（领取）则直接领取
    if d(text="满2.01可用").sibling(text="去使用").exists():
        print("ℹ️ 「满2.01可用」红包已领取，直接返回购买")
        click_and_wait(d, key_name="back")
    elif click_and_wait(d, d(text="满2.01可用").sibling(text="领取"), timeout=2.0):
        click_and_wait(d, d(text="确认领取"))
        click_and_wait(d, key_name="back")
    else:
        click_and_wait(d, d(description="立即领取"))
        click_and_wait(d, d(text="点击红包解锁"))
        print(f"🚀 开始执行【寻找 {target_count} 个省钱卡红包】任务...")
        scroll_count = 0
        while True:
            # 动态检测当前进度
            progress_node = d(textMatches=r"\d+/\d+")
            if progress_node.exists():
                curr_progress = progress_node.get_text()
                print(f"📊 当前红包收集进度: [{curr_progress}]")
                current_num, total_num = curr_progress.split("/")
                # 如果集齐 8 个最终是1元红包，跳过
                if total_num != str(target_count):
                    click_and_wait(d, key_name="back", repeat_times=2)
                    return
                # 如果集齐 5/5
                if current_num == total_num:
                    print(f"🎉 太棒了！已成功集齐 {target_count} 个红包！")
                    break
            # 检测当前屏幕是否有未点击的红包
            red_packet = d(resourceIdMatches=".*feeds-red-packet-task.*")
            if red_packet.exists(timeout=1.5):
                # 底部字条会遮挡点击，需要屏蔽
                _, center_y = red_packet.center()
                y_ratio = center_y / d.info['displayHeight']
                if y_ratio > 0.84:
                    scroll_by_ratio(d)
                    continue
                click_and_wait(d, red_packet)
                click_and_wait(d, key_name="back")
                # 点完退出来后先判断是否已集齐，避免最后一次多滑一屏
                if d(text=f"{target_count}/{target_count}").exists():
                    print(f"🎉 太棒了！已成功集齐 {target_count} 个红包！")
                    break
                # 向下滑动翻过该商品，寻找下一个
                scroll_by_ratio(d, dy_ratio=-0.66)
                continue
            # 滑动前先判断次数上限，避免多滑一屏或无限循环
            if scroll_count >= max_scrolls:
                print(f"⚠️ 已向下滑动 {max_scrolls} 次仍未集齐红包，跳过今日省钱卡任务")
                click_and_wait(d, key_name="back", repeat_times=2)
                return
            scroll_count += 1
            print(f"⏬ 当前屏无红包，向下滑动巡航 (第 {scroll_count}/{max_scrolls} 次)...")
            scroll_by_ratio(d, dy_ratio=-0.66, post_delay=1.5)
        # 任务完成后的领取
        click_and_wait(d, d(text="领红包"))
        click_and_wait(d, d(text="限时领"))
        click_and_wait(d, d(text="确认领取"))
        click_and_wait(d, key_name="back", repeat_times=2)

    # 购买商品
    click_and_wait(d, d(description="我的淘宝"))
    click_and_wait(d, d(description="收藏"))
    click_and_wait(d, pos=(0.208, 0.280))  # 收藏商品
    click_and_wait(d, d(resourceId="com.taobao.taobao:id/ll_tt_detail_bottom_bar").child(textMatches=r".*购买.*"))
    if verify_pay_price(d):
        click_and_wait(d, pos=(0.521, 0.933))  # 先用后付
    click_and_wait(d, key_name="back", repeat_times=3)


def run_daily(d):
    """
    淘宝日常任务全流程
    """
    restart_app(d, PACKAGE_NAME)

    for _ in range(2):
        click_and_wait(d, d(description="关闭按钮"), timeout=3.0)
        click_and_wait(d, d(description="我的淘宝"))
        if not d(description=VIP_NAME).wait(timeout=3.0):
            get_taobao_gold_coins(d)
            buy_savings_card_daily_item(d)
        else:
            buy_88vip_daily_item(d)
        switch_taobao_account(d)


if __name__ == "__main__":
    device = connect_device()
    run_daily(device)