# fbforge/fbforge/captcha.py
import json
import time
from urllib.request import Request, urlopen

TOKEN_JS = """
const token = arguments[0];
for (const id of ['g-recaptcha-response', 'h-captcha-response']) {
    let el = document.getElementById(id);
    if (!el) {
        el = document.createElement('textarea');
        el.id = id;
        el.name = id;
        el.style.display = 'none';
        document.body.appendChild(el);
    }
    el.value = token;
    el.innerHTML = token;
}
try { window.___grecaptcha_cfg.clients[0].aa.l.callback(token); } catch (e) {}
try { window.fc && window.fc.callback && window.fc.callback(token); } catch (e) {}
"""


class CapSolver:
    BASE = "https://api.capsolver.com"

    def __init__(self, api_key, task_type="ReCaptchaV2TaskProxyLess", timeout=180):
        self.api_key = api_key
        self.task_type = task_type
        self.timeout = timeout

    def _post(self, path, payload):
        request = Request(
            f"{self.BASE}{path}",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        with urlopen(request, timeout=30) as response:
            return json.loads(response.read().decode("utf-8", "ignore"))

    def solve(self, website_url, sitekey):
        created = self._post(
            "/createTask",
            {
                "clientKey": self.api_key,
                "task": {
                    "type": self.task_type,
                    "websiteURL": website_url,
                    "websiteKey": sitekey,
                },
            },
        )
        if created.get("errorId"):
            raise RuntimeError(created.get("errorDescription") or "createTask failed")
        task_id = created.get("taskId")
        if not task_id:
            return ""
        deadline = time.time() + self.timeout
        while time.time() < deadline:
            time.sleep(3)
            result = self._post("/getTaskResult", {"clientKey": self.api_key, "taskId": task_id})
            if result.get("errorId"):
                raise RuntimeError(result.get("errorDescription") or "getTaskResult failed")
            if result.get("status") == "ready":
                solution = result.get("solution") or {}
                return (
                    solution.get("gRecaptchaResponse")
                    or solution.get("hCaptchaResponse")
                    or solution.get("token")
                    or ""
                )
        return ""


def inject_token(driver, token):
    driver.execute_script(TOKEN_JS, token)
