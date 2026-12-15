from core import connect_device, click_and_wait
from apps.hellobike.ad_engine import is_on_welfare_home, run_video_ad_session


def watch_ads(
    d,
    max_videos: int = 30,
    stop_on_unknown: bool = True,
    timed_tracker=None,
    treasure_tracker=None,
    verbose: bool = False,
):
    """
    完成哈啰奖励金页面的「看视频赚奖励金」任务。
    点击「看视频」进入后优先通过弹窗「下一个视频」连续续播，回到主页后再检查是否仍有剩余次数。
    若传入 timed_tracker / treasure_tracker，任一倒计时就绪时会自动暂退主页领取后再继续观看。
    :param d: ui2设备对象
    :param max_videos: 单次运行最多观看视频条数（防止异常死循环）
    :param stop_on_unknown: 遇到未分类/无法关闭的新广告时，保存现场后是否立即抛出 UnknownAdError 退出脚本
    :param timed_tracker: 可选的 TimedRewardTracker 实例
    :param treasure_tracker: 可选的 TreasureBoxTracker 实例
    :param verbose: 调试时打印每轮 UI 摘要
    """
    remaining = max_videos
    task = d(text="看视频")

    def _should_pause() -> bool:
        if timed_tracker is not None and timed_tracker.is_due():
            return True
        if treasure_tracker is not None and treasure_tracker.is_due():
            return True
        return False

    has_tracker = timed_tracker is not None or treasure_tracker is not None

    while remaining > 0:
        if timed_tracker is not None:
            timed_tracker.try_claim_if_due(d)
        if treasure_tracker is not None:
            treasure_tracker.try_claim_if_due(
                d,
                timed_tracker=timed_tracker,
                stop_on_unknown=stop_on_unknown,
                verbose=verbose,
            )

        if not task.exists(timeout=2.0):
            break

        print(f"📺 进入【看视频赚奖励金】（剩余配额 {remaining}）...")
        click_and_wait(d, ui_obj=task, post_delay=5.0)

        # 若点击后仍停留在主页（如今日已看完/无广告填充），避免空转死循环
        if is_on_welfare_home(d):
            print("ℹ️ 点击「看视频」未进入广告页，结束看视频任务")
            break

        watched = run_video_ad_session(
            d,
            max_videos=remaining,
            stop_on_unknown=stop_on_unknown,
            should_pause_for_home=(_should_pause if has_tracker else None),
            verbose=verbose,
        )
        if watched <= 0:
            break
        remaining -= watched

    if timed_tracker is not None:
        timed_tracker.try_claim_if_due(d)
    if treasure_tracker is not None:
        treasure_tracker.try_claim_if_due(
            d,
            timed_tracker=timed_tracker,
            stop_on_unknown=stop_on_unknown,
            verbose=verbose,
        )

    print(f"✅ 【看视频赚奖励金】本轮共完成 {max_videos - remaining} 条广告")


if __name__ == "__main__":
    dev = connect_device()
    watch_ads(dev)
