# utils/retry.py
import requests
from tenacity import retry, retry_if_exception, stop_after_attempt, wait_exponential

from config.config import MAX_RETRIES
from utils.logger import logger


class PermanentError(Exception):
    """不应重试的错误，例如 404 / 回放不存在"""


class IncompleteDownload(Exception):
    """文件实际大小与 Content-Length 不一致，可续传重试"""


def is_retryable(e: BaseException) -> bool:
    if isinstance(e, PermanentError):
        return False
    if isinstance(e, requests.HTTPError):
        status = e.response.status_code if e.response is not None else 0
        return status == 429 or status >= 500
    return isinstance(e, (requests.ConnectionError, requests.Timeout,
        requests.exceptions.ChunkedEncodingError, IncompleteDownload, OSError))


def _log_retry(state) -> None:
    logger.warning("第 {} 次尝试失败，{:.0f} 秒后重试: {}",
        state.attempt_number, state.next_action.sleep, state.outcome.exception())


# 网络请求统一重试策略：指数退避 2s, 4s, 8s ... 最长 60s
network_retry = retry(
    retry=retry_if_exception(is_retryable),
    stop=stop_after_attempt(MAX_RETRIES),
    wait=wait_exponential(multiplier=2, max=60),
    before_sleep=_log_retry,
    reraise=True,
)
