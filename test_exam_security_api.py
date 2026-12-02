import unittest

from core.apis.exam_security_api import (
    EXAM_SAFE_PASSWORD_URL,
    ExamSafePasswordError,
    is_exam_safe_password_page,
    verify_exam_safe_password,
)
from ui.views.exam_view import ExamListLoadWorker


SAFE_PASSWORD_HTML = """
<!doctype html>
<html>
  <head><title>安全验证</title></head>
  <body>
    <div class="maskDiv checkPop">
      <div class="popHead">验证考试安全口令</div>
      <input id="password" type="password">
    </div>
  </body>
</html>
"""

EXAM_LIST_HTML = """
<div class="taskList">
  <ul>
    <li data="exam-1">
      <span class="list_li_tit">期中考试</span>
      <span class="list_class" title="一班">一班</span>
      <p class="list_li_time"><span>今天</span></p>
      <div class="piyuePcon"></div>
      <a class="piyueBtn" href="/mark">批阅</a>
    </li>
  </ul>
</div>
"""


class FakeResponse:
    def __init__(self, text="", payload=None, url=""):
        self.text = text
        self.payload = payload
        self.url = url
        self.status_code = 200

    def raise_for_status(self):
        pass

    def json(self):
        if self.payload is None:
            raise ValueError("not JSON")
        return self.payload


class FakeSession:
    def __init__(self, posts=None, gets=None):
        self.posts = list(posts or [])
        self.gets = list(gets or [])
        self.post_calls = []
        self.get_calls = []

    def post(self, url, **kwargs):
        self.post_calls.append((url, kwargs))
        return self.posts.pop(0)

    def get(self, url, **kwargs):
        self.get_calls.append((url, kwargs))
        return self.gets.pop(0)


class ExamSecurityAPITests(unittest.TestCase):
    def test_detects_visible_safe_password_page_not_other_password_fields(self):
        self.assertTrue(is_exam_safe_password_page(SAFE_PASSWORD_HTML))
        self.assertFalse(is_exam_safe_password_page("""
            <html><head><title>考试列表</title></head>
            <body><input id="password" type="password"></body></html>
        """))

    def test_verifies_password_and_returns_same_origin_redirect(self):
        session = FakeSession(posts=[FakeResponse(payload={
            "status": True,
            "url": "/mooc2-ans/tcm/course-manage",
        })])

        redirect_url = verify_exam_safe_password(
            session,
            "course-1",
            "cpi-1",
            "secret",
            referer="https://mooc2-gray.chaoxing.com/security",
        )

        self.assertEqual(
            redirect_url,
            "https://mooc2-gray.chaoxing.com/mooc2-ans/tcm/course-manage",
        )
        url, options = session.post_calls[0]
        self.assertEqual(url, EXAM_SAFE_PASSWORD_URL)
        self.assertEqual(
            options["data"],
            {
                "courseId": "course-1",
                "cpi": "cpi-1",
                "password": "secret",
            },
        )

    def test_rejects_bad_password_with_server_message(self):
        session = FakeSession(posts=[FakeResponse(payload={
            "status": False,
            "msg": "安全口令错误",
        })])

        with self.assertRaisesRegex(ExamSafePasswordError, "安全口令错误"):
            verify_exam_safe_password(session, "course-1", "cpi-1", "wrong")

    def test_rejects_external_redirect_url(self):
        session = FakeSession(posts=[FakeResponse(payload={
            "status": True,
            "url": "https://example.com/",
        })])

        with self.assertRaisesRegex(RuntimeError, "无效跳转地址"):
            verify_exam_safe_password(session, "course-1", "cpi-1", "secret")

    def test_exam_worker_prompts_then_retries_after_successful_verification(self):
        session = FakeSession(posts=[
            FakeResponse(
                text=SAFE_PASSWORD_HTML,
                url=ExamListLoadWorker.URL,
            ),
            FakeResponse(payload={"status": True, "url": ""}),
            FakeResponse(text=EXAM_LIST_HTML, url=ExamListLoadWorker.URL),
        ])
        worker = ExamListLoadWorker(
            session,
            {"courseid": "course-1", "cpi": "cpi-1"},
            "class-1",
            7,
            safe_password="secret",
        )
        loaded = []
        failures = []
        worker.loaded.connect(lambda *args: loaded.append(args))
        worker.failed.connect(lambda *args: failures.append(args))

        worker.run()

        self.assertEqual(failures, [])
        self.assertEqual(len(loaded), 1)
        self.assertEqual(loaded[0][0], 7)
        self.assertEqual(loaded[0][1][0]["id"], "exam-1")
        self.assertEqual(session.post_calls[1][0], EXAM_SAFE_PASSWORD_URL)
        self.assertEqual(len(session.post_calls), 3)

    def test_exam_worker_follows_verification_response_url(self):
        target_url = (
            f"{ExamListLoadWorker.URL}"
            "?courseid=returned-course&clazzid=returned-class"
            "&cpi=returned-cpi"
        )
        session = FakeSession(
            posts=[
                FakeResponse(
                    text=SAFE_PASSWORD_HTML,
                    url=ExamListLoadWorker.URL,
                ),
                FakeResponse(payload={
                    "msg": "sucess！",
                    "url": target_url,
                    "status": True,
                }),
            ],
            gets=[FakeResponse(text=EXAM_LIST_HTML, url=target_url)],
        )
        worker = ExamListLoadWorker(
            session,
            {"courseid": "course-1", "cpi": "cpi-1"},
            "class-1",
            9,
            safe_password="secret",
        )
        loaded = []
        failures = []
        worker.loaded.connect(lambda *args: loaded.append(args))
        worker.failed.connect(lambda *args: failures.append(args))

        worker.run()

        self.assertEqual(failures, [])
        self.assertEqual(session.get_calls[0][0], target_url)
        self.assertEqual(len(loaded), 1)
        self.assertEqual(loaded[0][1][0]["id"], "exam-1")
        self.assertEqual(loaded[0][1][0]["course_id"], "returned-course")
        self.assertEqual(loaded[0][1][0]["class_id"], "returned-class")
        self.assertEqual(loaded[0][1][0]["cpi"], "returned-cpi")

    def test_exam_worker_requests_password_without_submitting_any(self):
        session = FakeSession(posts=[FakeResponse(
            text=SAFE_PASSWORD_HTML,
            url=ExamListLoadWorker.URL,
        )])
        worker = ExamListLoadWorker(
            session,
            {"courseid": "course-1", "cpi": "cpi-1"},
            "class-1",
            8,
        )
        password_requests = []
        worker.password_required.connect(
            lambda *args: password_requests.append(args)
        )

        worker.run()

        self.assertEqual(len(password_requests), 1)
        self.assertEqual(password_requests[0][0], 8)
        self.assertEqual(len(session.post_calls), 1)

    def test_exam_worker_requests_password_again_when_rejected(self):
        session = FakeSession(posts=[
            FakeResponse(
                text=SAFE_PASSWORD_HTML,
                url=ExamListLoadWorker.URL,
            ),
            FakeResponse(payload={
                "status": False,
                "msg": "安全口令错误",
            }),
        ])
        worker = ExamListLoadWorker(
            session,
            {"courseid": "course-1", "cpi": "cpi-1"},
            "class-1",
            10,
            safe_password="wrong",
        )
        password_rejections = []
        failures = []
        worker.password_rejected.connect(
            lambda *args: password_rejections.append(args)
        )
        worker.failed.connect(lambda *args: failures.append(args))

        worker.run()

        self.assertEqual(failures, [])
        self.assertEqual(len(password_rejections), 1)
        self.assertEqual(password_rejections[0][0], 10)
        self.assertEqual(password_rejections[0][3], "安全口令错误")
        self.assertEqual(worker.safe_password, "")


if __name__ == "__main__":
    unittest.main()
