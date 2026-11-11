# src/spider.py
from datetime import datetime, timedelta
import json
import requests
from utils.cookies import CookieManager
from utils.logger import logger
from utils.retry import network_retry, PermanentError
from config.config import COURSE_DATA_API, SCHOOL_DATA_API, DATE_FORMAT, CONNECT_TIMEOUT, READ_TIMEOUT

PER_PAGE = 100


class AuthError(PermanentError):
    """登录失效 / 无权限，需要重新登录"""


class Spider:
    def __init__(self, cookie_manager: CookieManager):
        self.cookie_manager = cookie_manager
        self.session = requests.Session()
        self.session.cookies.update(cookie_manager.to_requests_cookies())
        self.courses_api = COURSE_DATA_API
        self.school_api = SCHOOL_DATA_API

    @network_retry
    def _post(self, api: str, action: str, data: dict) -> dict:
        result = self.session.post(api, data=data, params={"action": action},
            timeout=(CONNECT_TIMEOUT, READ_TIMEOUT))
        result.raise_for_status()
        content = json.loads(result.content.decode("utf-8-sig"))
        error_info = content.get("error_info") or {}
        # errno 1（个别接口为 0）表示成功，其余为接口错误
        errno = error_info.get("errno", 1)
        if errno not in (0, 1) and not content.get("data"):
            message = f"接口 {action} 返回错误 errno={errno}: {error_info.get('error')}"
            if errno in (101, 102):  # 101 未登录，102 无权限
                raise AuthError(message + "，登录可能已失效，请删除 data/cookies.json 后重新运行")
            raise PermanentError(message)
        return content

    def get_video(self, course_id: int, class_id: int, page: int = 1, per_page: int = 100) -> list[str]:
        """根据id获取到视频地址数据，没有回放时返回空列表"""
        logger.info(f"开始获取视频地址:{course_id}-{class_id}")
        data = {
            "courseId": course_id,
            "classId": class_id,
            "page": page,
            "perpage": per_page,
        }

        video_content = self._post(self.school_api, "getClassVodList", data)
        video_infos = ((video_content.get("data") or {}).get("VodInfo") or {}).get("FileList") or []
        video_list = []
        for video_info in video_infos:
            playset = video_info.get("Playset") or []
            if playset and playset[0].get("Url"):
                video_list.append(playset[0]["Url"])
        if not video_list:
            logger.warning(f"{course_id}-{class_id} 没有可用的回放视频")
        return video_list

    def get_courses_by_single_day(self, date: str) -> list[dict]:
        """
        获取某一天的所有课程（处理分页）。某页多次重试仍失败时抛出异常，避免静默漏课

        :param date: 日期，格式为 "年-月-日"，如 "2025-03-09"
        :return: 该天的所有课程列表
        """
        logger.info(f"开始获取 {date} 的课程")

        # 将日期转换为该天的时间戳范围
        day_start = int(datetime.strptime(date, DATE_FORMAT).timestamp())
        day_end = day_start + 86400 - 1  # 该天的最后一秒

        all_courses = []
        page = 1

        while True:
            logger.info(f"获取 {date} 第 {page} 页的课程")
            data = {
                "withAuth": 1,
                "classStatus": 3,
                "page": page,
                "perpage": PER_PAGE,
                "timeRange": json.dumps({
                    "startTime": day_start,
                    "endTime": day_end
                }),
                "sort": json.dumps({
                    "sortName": "classBtime",
                    "sortValue": 2
                })
            }

            courses_content = self._post(self.courses_api, "getClassListNew", data)
            courses = (courses_content.get("data") or {}).get("classList") or []

            all_courses.extend(courses)
            logger.info(f"{date} 第 {page} 页获取 {len(courses)} 条课程")

            # 如果返回的课程数少于一页，说明已经是最后一页
            if len(courses) < PER_PAGE:
                break

            page += 1

        logger.info(f"{date} 已获取全部课程，共 {len(all_courses)} 条")
        return all_courses

    def get_courses_by_date_range(self, start_date: str, end_date: str) -> list[dict]:
        """
        获取时间段内每一天的所有课程

        :param start_date: 开始日期，格式为 "年-月-日"，如 "2025-03-09"
        :param end_date: 结束日期，格式为 "年-月-日"，如 "2025-03-15"
        :return: 时间段内的所有课程列表
        """
        logger.info(f"开始获取 {start_date} 到 {end_date} 的课程")

        all_courses = []
        current_date = datetime.strptime(start_date, DATE_FORMAT)
        end_datetime = datetime.strptime(end_date, DATE_FORMAT)

        while current_date <= end_datetime:
            date_str = current_date.strftime(DATE_FORMAT)
            courses = self.get_courses_by_single_day(date_str)
            all_courses.extend(courses)
            current_date += timedelta(days=1)

        logger.info(f"共获取 {len(all_courses)} 条课程")
        return all_courses
