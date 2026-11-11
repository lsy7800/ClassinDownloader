# main.py
import argparse
import json
import sys
import time
from datetime import datetime
from pathlib import Path

from config.config import DOWNLOAD_DIR, MAX_ROUNDS, ROUND_INTERVAL
from utils.browser import Browser
from utils.cookies import CookieManager
from utils.logger import logger
from utils.date_validator import validate_date_format, validate_date_range
from utils.retry import PermanentError
from src.auth import LoginManager
from src.spider import Spider, AuthError
from src.downloader import Downloader
from src.manifest import Manifest, DONE, FAILED, GONE, PENDING


def login() -> CookieManager:
    """登录并返回 cookies 管理器，失败时直接退出程序"""
    # 1. 启动浏览器
    browser = Browser(headless=False)
    driver = browser.driver

    # 2. 初始化 cookies 管理器
    cookie_manager = CookieManager()

    # 3. 尝试加载 cookies
    try:
        if cookie_manager.load(driver, "https://www.eeo.cn/cn"):
            logger.info("cookies 已加载，检查是否过期")

            # 先检查 cookies 文件中是否有过期的 cookie
            if cookie_manager.is_cookie_expired():
                logger.warning("cookies 已过期，清除并重新登录")
                login_manager = LoginManager(driver, cookie_manager)
                if not login_manager.login(clear_old_cookies=True):
                    logger.error("登录失败，程序退出")
                    browser.quit()
                    sys.exit(1)
            else:
                # cookies 未过期，验证登录状态
                driver.get("https://www.eeo.cn/cn")
                time.sleep(2)

                if "login" in driver.current_url:
                    logger.warning("cookies 验证失败（URL 包含 login），重新登录")
                    login_manager = LoginManager(driver, cookie_manager)
                    if not login_manager.login(clear_old_cookies=True):
                        logger.error("登录失败，程序退出")
                        browser.quit()
                        sys.exit(1)
                else:
                    logger.info("cookies 验证成功，可以继续使用")
        else:
            logger.info("cookies 文件不存在，需要重新登录")
            login_manager = LoginManager(driver, cookie_manager)
            if not login_manager.login(clear_old_cookies=False):
                logger.error("登录失败，程序退出")
                browser.quit()
                sys.exit(1)
    except Exception as e:
        logger.error("登录过程异常: {}", e)
        browser.quit()
        sys.exit(1)

    # 4. 关闭浏览器
    browser.quit()
    return cookie_manager


def ask_courses(spider: Spider) -> list[dict]:
    """交互式菜单：选择单日/多日并获取课程列表"""
    while True:
        print("\n" + "="*50)
        print("请选择查询方式:")
        print("1. 下载单日课程")
        print("2. 下载多日课程")
        print("="*50)

        choice = input("请输入选项 (1 或 2): ").strip()

        if choice == "1":
            while True:
                date = input("请输入日期 (格式: 年-月-日，如 2025-03-09): ").strip()
                if validate_date_format(date):
                    start_date = end_date = date
                    break
                print("日期格式错误，请重新输入")
        elif choice == "2":
            while True:
                start_date = input("请输入开始日期 (格式: 年-月-日，如 2025-03-09): ").strip()
                end_date = input("请输入结束日期 (格式: 年-月-日，如 2025-03-15): ").strip()
                if validate_date_range(start_date, end_date):
                    break
                print("日期格式或范围错误，请重新输入")
        else:
            print("选项错误，请输入 1 或 2")
            continue

        courses = spider.get_courses_by_date_range(start_date, end_date)
        if courses:
            return courses
        logger.warning(f"{start_date} 到 {end_date} 没有课程")


def safe_name(name: str) -> str:
    return name.replace(" ", "").replace("/", "_")


def collect_tasks(spider: Spider, manifest: Manifest, courses: list[dict]) -> list[str]:
    """阶段 A：获取每节课的视频地址并写入任务清单；返回获取失败的课程"""
    collect_failures = []
    for course in courses:
        class_name = course["className"]
        class_id = course["id"]
        logger.info("课程: {} (courseId={}, classId={})", class_name, course["courseId"], class_id)
        try:
            url_list = spider.get_video(course["courseId"], class_id)
        except AuthError:
            raise
        except Exception as e:
            logger.error("获取视频地址失败: {} ({}), 错误: {}", class_name, class_id, e)
            collect_failures.append(f"{class_name} ({class_id}): {e}")
            continue

        # 子文件夹为课程名；文件名带上课时间，避免同名课程互相覆盖
        folder = safe_name(class_name.split(" ")[0])
        class_time = datetime.fromtimestamp(course["classBtime"]).strftime("%Y%m%d_%H%M")
        for index, url in enumerate(url_list):
            filename = f"{safe_name(class_name)}-{class_time}-{index + 1}.mp4"
            task = manifest.upsert_task(
                f"{class_id}-{index + 1}",
                course_id=course["courseId"], class_id=class_id, class_name=class_name,
                index=index + 1, url=url, path=f"{folder}/{filename}",
            )
            # 已标记完成但文件被删了，重新下载
            if task["status"] == DONE and not (DOWNLOAD_DIR / task["path"]).exists():
                manifest.mark(f"{class_id}-{index + 1}", PENDING)
    return collect_failures


def download_round(downloader: Downloader, manifest: Manifest) -> None:
    """阶段 B：下载清单中所有未完成的任务，单个失败不影响其他任务"""
    tasks = manifest.pending_tasks()
    for i, (key, task) in enumerate(tasks, 1):
        save_path = DOWNLOAD_DIR / task["path"]
        logger.info("[{}/{}] {}", i, len(tasks), task["path"])
        if save_path.exists():
            manifest.mark(key, DONE, size=save_path.stat().st_size, last_error=None)
            logger.info("文件已存在，跳过: {}", save_path.name)
            continue
        try:
            size = downloader.download(task["url"], save_path)
            manifest.mark(key, DONE, size=size, last_error=None)
        except PermanentError as e:
            logger.error("视频不存在，不再重试: {}, 错误: {}", save_path.name, e)
            manifest.mark(key, GONE, last_error=str(e))
        except Exception as e:
            logger.error("下载失败: {}, 错误: {}", save_path.name, e)
            manifest.mark(key, FAILED, attempts=task["attempts"] + 1, last_error=str(e))


def run_downloads(downloader: Downloader, manifest: Manifest) -> None:
    """多轮下载，直到没有未完成任务或达到最大轮数"""
    for round_no in range(1, MAX_ROUNDS + 1):
        remaining = len(manifest.pending_tasks())
        if not remaining:
            return
        logger.info("===== 第 {}/{} 轮下载，待处理 {} 个 =====", round_no, MAX_ROUNDS, remaining)
        download_round(downloader, manifest)
        if manifest.pending_tasks() and round_no < MAX_ROUNDS:
            logger.info("仍有未完成任务，{} 秒后开始下一轮", ROUND_INTERVAL)
            time.sleep(ROUND_INTERVAL)


def print_summary(manifest: Manifest, collect_failures: list[str] | None = None) -> None:
    s = manifest.summary()
    logger.info("下载汇总: 共 {} | 完成 {} | 不存在 {} | 未完成 {}",
        s["total"], s[DONE], s[GONE], s[PENDING] + s[FAILED])
    for item in s["unfinished_items"]:
        logger.warning("未完成: {} - {}", item["path"], item["error"])
    for item in collect_failures or []:
        logger.warning("课程视频地址获取失败: {}", item)
    if s["unfinished_items"] or collect_failures:
        logger.warning("存在未完成项，可运行 `python main.py --resume`（或用相同日期重新运行）继续补下")
    elif s["total"]:
        logger.info("清单中的视频已全部处理完成")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="ClassIn 课程回放下载器，不带参数时进入交互菜单")
    parser.add_argument("--date", help="下载单日课程，如 2025-03-09")
    parser.add_argument("--start", help="多日课程开始日期")
    parser.add_argument("--end", help="多日课程结束日期")
    parser.add_argument("--resume", action="store_true", help="不重新查询课程，只下载清单中未完成的任务")
    parser.add_argument("--status", action="store_true", help="只输出任务清单汇总（JSON）")
    args = parser.parse_args()

    if args.date and not validate_date_format(args.date):
        parser.error("--date 格式错误")
    if bool(args.start) != bool(args.end):
        parser.error("--start 和 --end 需要同时指定")
    if args.start and not validate_date_range(args.start, args.end):
        parser.error("--start/--end 格式或范围错误")
    return args


def main():
    args = parse_args()
    manifest = Manifest()

    if args.status:
        print(json.dumps(manifest.summary(), ensure_ascii=False, indent=2))
        return

    logger.info("程序启动")
    cookie_manager = login()
    logger.info("登录流程完成，开始构建信息")

    spider = Spider(cookie_manager)
    downloader = Downloader(cookie_manager)
    collect_failures = []

    try:
        if not args.resume:
            if args.date:
                courses = spider.get_courses_by_single_day(args.date)
            elif args.start:
                courses = spider.get_courses_by_date_range(args.start, args.end)
            else:
                courses = ask_courses(spider)
            logger.info(f"获取到 {len(courses)} 条课程")
            collect_failures = collect_tasks(spider, manifest, courses)

        run_downloads(downloader, manifest)
    except AuthError as e:
        logger.error(str(e))
    except KeyboardInterrupt:
        logger.warning("用户中断，已下载的部分会保留，下次运行 --resume 可继续")
    except Exception as e:
        logger.exception("程序异常: {}", e)

    print_summary(manifest, collect_failures)
    logger.info("程序结束")


if __name__ == "__main__":
    main()
