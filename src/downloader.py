# src/downloader.py
from pathlib import Path

import requests
from tqdm import tqdm

from config.config import DOWNLOAD_DIR, CONNECT_TIMEOUT, READ_TIMEOUT
from utils.cookies import CookieManager
from utils.logger import logger
from utils.retry import network_retry, PermanentError, IncompleteDownload

CHUNK_SIZE = 1024 * 256


class Downloader:
    def __init__(self, cookie_manager: CookieManager, download_dir: Path = DOWNLOAD_DIR):
        self.download_dir = download_dir
        self.download_dir.mkdir(parents=True, exist_ok=True)
        self.cookie_manager = cookie_manager

        self.session = requests.Session()
        self.session.cookies.update(self.cookie_manager.to_requests_cookies())

    @network_retry
    def _do_download(self, url: str, save_path: Path) -> int:
        """下载到 .part 文件，支持断点续传；返回最终文件大小"""
        part_path = save_path.with_name(save_path.name + ".part")
        existing = part_path.stat().st_size if part_path.exists() else 0
        headers = {"Range": f"bytes={existing}-"} if existing else None

        with self.session.get(url, stream=True, headers=headers,
                              timeout=(CONNECT_TIMEOUT, READ_TIMEOUT)) as r:
            if r.status_code in (403, 404, 410):
                raise PermanentError(f"HTTP {r.status_code}")
            if r.status_code == 416:
                # Range 不合法（.part 异常），删掉从头下载
                part_path.unlink(missing_ok=True)
                raise IncompleteDownload("Range 不被接受，重新下载")
            r.raise_for_status()

            if r.status_code == 206:
                logger.info("断点续传，从 {:.1f} MB 处继续", existing / 1024 / 1024)
                mode = "ab"
            else:
                existing = 0
                mode = "wb"

            content_length = int(r.headers.get("Content-Length", 0))
            total = existing + content_length if content_length else None

            with open(part_path, mode) as f, tqdm(
                total=total, initial=existing, unit="B", unit_scale=True, desc=save_path.name,
            ) as bar:
                for chunk in r.iter_content(chunk_size=CHUNK_SIZE):
                    if chunk:
                        f.write(chunk)
                        bar.update(len(chunk))

        size = part_path.stat().st_size
        if total and size != total:
            raise IncompleteDownload(f"文件不完整: {size}/{total}")
        part_path.replace(save_path)
        return size

    def download(self, url: str, save_path: Path) -> int:
        """下载单个文件，返回文件大小；失败时抛出异常（PermanentError 表示无需再重试）"""
        save_path.parent.mkdir(parents=True, exist_ok=True)
        logger.info("开始下载: {}", save_path.name)
        size = self._do_download(url, save_path)
        logger.info("下载完成: {} ({:.1f} MB)", save_path, size / 1024 / 1024)
        return size
