import argparse
import json
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable, List, Tuple

from core import connect_device, ensure_unlocked
from apps.taobao.main import run_daily as taobao_daily
from apps.hellobike.main import run_daily as hellobike_daily

PROJECT_ROOT = Path(__file__).resolve().parent
LOGS_DIR = PROJECT_ROOT / "logs"
STATE_FILE = LOGS_DIR / "daily_state.json"

TaskItem = Tuple[str, str, Callable]

TASKS: List[TaskItem] = [
    ("taobao", "淘宝", taobao_daily),
    ("hellobike", "哈啰单车", hellobike_daily),
]


class _TeeStream:
    """将输出同时写入原终端流与本地日志文件。"""

    def __init__(self, primary, log_fp):
        self.primary = primary
        self.log_fp = log_fp

    def write(self, data: str) -> int:
        if self.primary is not None:
            self.primary.write(data)
        self.log_fp.write(data)
        return len(data)

    def flush(self) -> None:
        if self.primary is not None:
            self.primary.flush()
        self.log_fp.flush()

    def isatty(self) -> bool:
        return bool(self.primary and getattr(self.primary, "isatty", lambda: False)())


def _prune_old_logs(log_dir: Path, keep_days: int = 14) -> None:
    cutoff = datetime.now().date() - timedelta(days=keep_days)
    for log_file in log_dir.glob("*.log"):
        try:
            file_date = datetime.strptime(log_file.stem, "%Y-%m-%d").date()
            if file_date < cutoff:
                log_file.unlink()
        except ValueError:
            continue


def _setup_logging(today_str: str):
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    _prune_old_logs(LOGS_DIR)
    log_path = LOGS_DIR / f"{today_str}.log"
    log_fp = log_path.open("a", encoding="utf-8")
    log_fp.write(f"\n===== 运行开始: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} =====\n")
    log_fp.flush()
    orig_stdout, orig_stderr = sys.stdout, sys.stderr
    sys.stdout = _TeeStream(orig_stdout, log_fp)
    sys.stderr = _TeeStream(orig_stderr, log_fp)
    return orig_stdout, orig_stderr, log_fp


def _load_daily_state(today_str: str) -> dict:
    if STATE_FILE.is_file():
        try:
            data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data.get("date") == today_str and isinstance(data.get("completed"), dict):
                return data
        except (OSError, ValueError):
            pass
    return {"date": today_str, "completed": {}}


def _save_daily_state(state: dict) -> None:
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="每日全自动 Android 日常任务调度入口")
    parser.add_argument(
        "--only",
        choices=["all", "taobao", "hellobike"],
        default="all",
        help="指定只运行单个任务或全部任务（默认 all）",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="忽略今日已完成记录，强制重新执行",
    )
    parser.add_argument(
        "--no-unlock",
        action="store_true",
        help="跳过自动锁屏检测与解锁步骤",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    today_str = datetime.now().strftime("%Y-%m-%d")
    orig_stdout, orig_stderr, log_fp = _setup_logging(today_str)

    try:
        print("=" * 40)
        print("🚀 开始执行每日全自动日常任务...")
        print("=" * 40)

        selected_tasks = [t for t in TASKS if args.only == "all" or t[0] == args.only]
        state = _load_daily_state(today_str)

        if args.force:
            pending_tasks = selected_tasks
        else:
            pending_tasks = []
            for key, label, fn in selected_tasks:
                if key in state["completed"]:
                    print(f"⏭️ 【{label}】今日已完成 ({state['completed'][key]})，自动跳过")
                else:
                    pending_tasks.append((key, label, fn))

        if not pending_tasks:
            print("✅ 今日选定任务均已执行完毕，无需重复连接手机（如需重跑请加 --force）。")
            return 0

        # 1. 连接设备（动态读取 .env 中 DEVICE_IP_FILE 指向的最新 IP，支持开机等网重试）
        d = connect_device()

        # 2. 自动检测并穿透锁屏
        if not args.no_unlock:
            if not ensure_unlocked(d):
                print("❌ 手机未能解锁，已中止任务执行（未记录完成状态）。")
                return 1

        # 3. 依次执行待办任务（淘宝优先，哈啰在后）
        has_error = False
        total = len(pending_tasks)
        for idx, (key, label, runner) in enumerate(pending_tasks, start=1):
            print(f"\n📌 [{idx}/{total}] 开始执行【{label}】日常任务...")
            try:
                runner(d)
                state["completed"][key] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                _save_daily_state(state)
                print(f"✅ 【{label}】任务执行完毕！")
            except Exception as e:
                has_error = True
                print(f"❌ 【{label}】执行异常: {e}")

            if idx < total:
                time.sleep(3.0)

        print("\n" + "=" * 40)
        if has_error:
            print("⚠️ 今日自动化任务已结束，但存在失败项，下次运行将自动补跑失败任务。")
        else:
            print("🎉 今日全部自动化日常任务已顺利结束！")
        print("=" * 40)
        return 1 if has_error else 0
    finally:
        sys.stdout.flush()
        sys.stderr.flush()
        sys.stdout = orig_stdout
        sys.stderr = orig_stderr
        log_fp.close()


if __name__ == "__main__":
    raise SystemExit(main())
