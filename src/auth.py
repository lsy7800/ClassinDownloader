# src/auth.py
import time
from selenium.webdriver.common.by import By
from selenium.webdriver.remote.webdriver import WebDriver
from config.config import CLASSIN_USERNAME, CLASSIN_PASSWORD, LOGIN_TIMEOUT
from utils.logger import logger
from utils.cookies import CookieManager

# 登录成功后才会下发的会话 cookie，缺少它们时接口会返回"无权限"
SESSION_COOKIES = ("_eeos_sid", "_eeos_nsid")


class LoginManager:
    def __init__(self, driver: WebDriver, cookie_manager: CookieManager):
        self.driver = driver
        self.cookie_manager = cookie_manager

    def login(self, clear_old_cookies: bool = True) -> bool:
        logger.info("开始登录 ClassIn")
        # 如果需要，清理旧的 cookies
        if clear_old_cookies:
            self.cookie_manager.clear(self.driver)
        self.driver.get("https://www.eeo.cn/cn/login")
        time.sleep(5)
        try:
            username_input = self.driver.find_element(By.ID, "accountInput")
            password_input = self.driver.find_element(By.XPATH, "//input[@type='password']")
            checkbox = self.driver.find_element(By.CSS_SELECTOR, ".agreement-wrap input.el-checkbox__original")
            submit_btn = self.driver.find_element(By.CLASS_NAME, "submit-btn")
        except Exception as e:
            logger.error("未找到登录表单元素: {}", e)
            return False

        username_input.clear()
        username_input.send_keys(CLASSIN_USERNAME)

        password_input.clear()
        password_input.send_keys(CLASSIN_PASSWORD)

        self.driver.execute_script("arguments[0].click();", checkbox)

        submit_btn.click()

        if self._wait_login_success():
            logger.info("登录成功，保存 cookies")
            self.cookie_manager.save(self.driver)
            return True
        else:
            logger.error("登录失败，请检查账号密码或验证码")
            return False

    def _wait_login_success(self) -> bool:
        """轮询等待登录完成：离开登录页且拿到会话 cookie。期间可在浏览器中手动完成验证码/选择学校"""
        logger.info("等待登录完成（最长 {} 秒），如有验证码或选择学校请在浏览器中手动完成", LOGIN_TIMEOUT)
        deadline = time.time() + LOGIN_TIMEOUT
        while time.time() < deadline:
            if self._check_login_success():
                # 再等几秒，让跳转后的页面写完其余 cookies
                time.sleep(3)
                return True
            time.sleep(2)
        logger.error("等待登录超时，当前页面: {}，已有 cookies: {}", self.driver.current_url,
            [c["name"] for c in self.driver.get_cookies()])
        return False

    def _check_login_success(self) -> bool:
        current_url = self.driver.current_url or ""
        if not current_url or "login" in current_url:
            return False
        names = {c["name"] for c in self.driver.get_cookies()}
        return any(name in names for name in SESSION_COOKIES)
