import unittest
from unittest.mock import Mock

from core.apis.exam_paper_library_api import (
    EXAM_PAPER_COPY_URL,
    EXAM_PAPER_DELETE_URL,
    EXAM_PAPER_FOLDER_LIST_URL,
    EXAM_PAPER_LIBRARY_URL,
    EXAM_PAPER_MOVE_URL,
    EXAM_PAPER_RENAME_URL,
    EXAM_PUBLISH_URL,
    EXAM_PUBLISH_OBJECTS_URL,
    copy_exam_paper,
    delete_exam_paper,
    fetch_exam_publish_students,
    fetch_exam_paper_folders,
    fetch_exam_paper_library_folder_html,
    fetch_exam_paper_library_html,
    move_exam_paper,
    publish_exam_paper,
    rename_exam_paper,
)


class ExamPaperLibraryAPITests(unittest.TestCase):
    def setUp(self):
        self.session = Mock()
        self.response = Mock(
            status_code=200,
            url=EXAM_PAPER_LIBRARY_URL,
            text="<html>library</html>",
        )
        self.session.get.return_value = self.response
        self.session.post.return_value = self.response

    def test_fetches_library_with_course_context_and_all_class_scope(self):
        html = fetch_exam_paper_library_html(
            self.session,
            {"courseid": "course-1", "cpi": "cpi-1", "ut": "t"},
        )

        self.assertEqual(html, "<html>library</html>")
        request = self.session.get.call_args
        self.assertEqual(request.args[0], EXAM_PAPER_LIBRARY_URL)
        self.assertEqual(request.kwargs["params"], {
            "clazzid": "-1",
            "courseid": "course-1",
            "ut": "t",
            "cpi": "cpi-1",
            "topicid": "0",
            "perspectiveType": "0",
        })
        self.assertEqual(request.kwargs["timeout"], 20)

    def test_missing_course_parameters_fail_before_request(self):
        with self.assertRaisesRegex(ValueError, "课程参数缺失"):
            fetch_exam_paper_library_html(self.session, {})

        self.session.get.assert_not_called()

    def test_fetches_publish_students_without_retaining_api_tokens(self):
        self.response.json.return_value = {
            "grouData": [],
            "personData": [{
                "personId": 123,
                "userName": "学生姓名",
                "aliasName": "学号",
                "loginName": "login",
                "userId": "user-1",
                "token": "sensitive-student-token",
            }],
        }

        students = fetch_exam_publish_students(
            self.session,
            {"courseid": "course-1", "cpi": "cpi-1", "ut": "t"},
            "class-1",
        )

        self.assertEqual(students, [{
            "person_id": "123",
            "name": "学生姓名",
            "alias_name": "学号",
            "login_name": "login",
        }])
        request = self.session.get.call_args
        self.assertEqual(request.args[0], EXAM_PUBLISH_OBJECTS_URL)
        self.assertEqual(request.kwargs["params"], {
            "courseid": "course-1",
            "clazzid": "class-1",
            "groupId": "0",
            "cpi": "cpi-1",
            "ut": "t",
        })
        self.assertNotIn("sensitive-student-token", repr(students))
        self.assertIn(
            "/exam/test/topublish",
            request.kwargs["headers"]["Referer"],
        )

    def test_publish_student_request_requires_course_and_class(self):
        with self.assertRaisesRegex(ValueError, "课程或班级参数缺失"):
            fetch_exam_publish_students(
                self.session,
                {"courseid": "course-1", "cpi": "cpi-1"},
                "",
            )
        self.session.get.assert_not_called()

    def test_publish_student_request_rejects_malformed_response(self):
        self.response.json.return_value = {"grouData": [], "personData": {}}

        with self.assertRaisesRegex(RuntimeError, "无效结果"):
            fetch_exam_publish_students(
                self.session,
                {"courseid": "course-1", "cpi": "cpi-1"},
                "class-1",
            )

    def test_posts_exam_publish_form_and_parses_success_response(self):
        self.response.json.return_value = {
            "status": "success",
            "msg": "发送成功",
        }

        result = publish_exam_paper(
            self.session,
            {"courseid": "course-1", "cpi": "cpi-1", "ut": "t"},
            "-1",
            "paper-1",
            "100",
            {
                "publishObj": '[{"classid":123,"publishType":0}]',
                "startTime": "2026-11-08 21:00:00",
                "endTime": "2026-11-10 21:00:00",
                "limitTime": "60",
            },
        )

        self.assertEqual(
            result, {"status": "success", "msg": "发送成功"}
        )
        request = self.session.post.call_args
        self.assertEqual(request.args[0], EXAM_PUBLISH_URL)
        self.assertEqual(request.kwargs["data"]["courseid"], "course-1")
        self.assertEqual(request.kwargs["data"]["clazzid"], "-1")
        self.assertEqual(request.kwargs["data"]["paperid"], "paper-1")
        self.assertEqual(request.kwargs["data"]["cpi"], "cpi-1")
        self.assertEqual(
            request.kwargs["data"]["publishObj"],
            '[{"classid":123,"publishType":0}]',
        )
        self.assertEqual(request.kwargs["timeout"], 20)
        self.assertEqual(
            request.kwargs["headers"]["Content-Type"],
            "application/x-www-form-urlencoded; charset=UTF-8",
        )
        self.assertIn(
            "/exam/test/topublish?",
            request.kwargs["headers"]["Referer"],
        )

    def test_publish_request_requires_context_and_publish_object(self):
        with self.assertRaisesRegex(ValueError, "课程或试卷参数缺失"):
            publish_exam_paper(
                self.session, {}, "-1", "paper-1", "100", {}
            )
        with self.assertRaisesRegex(ValueError, "发放对象参数无效"):
            publish_exam_paper(
                self.session,
                {"courseid": "course-1", "cpi": "cpi-1"},
                "-1",
                "paper-1",
                "100",
                {"publishObj": "not-json"},
            )
        self.session.post.assert_not_called()

    def test_publish_request_handles_permission_password_response(self):
        self.response.json.return_value = {
            "permissionPasswordRequired": True,
            "msg": "需要权限密码",
        }

        result = publish_exam_paper(
            self.session,
            {"courseid": "course-1", "cpi": "cpi-1", "ut": "t"},
            "-1",
            "paper-1",
            "100",
            {"publishObj": '[{"classid":123,"publishType":0}]'},
        )

        self.assertEqual(
            result,
            {
                "status": "permissionPasswordRequired",
                "msg": "需要权限密码",
            },
        )

    def test_login_redirect_reports_expired_session(self):
        self.response.url = "https://passport2.chaoxing.com/login"

        with self.assertRaisesRegex(RuntimeError, "登录状态已失效"):
            fetch_exam_paper_library_html(
                self.session,
                {"courseid": "course-1", "cpi": "cpi-1"},
            )

    def test_posts_folder_id_and_preserves_dynamic_hidden_fields(self):
        html = fetch_exam_paper_library_folder_html(
            self.session,
            {"courseid": "course-1", "cpi": "cpi-1", "ut": "t"},
            "class-1",
            "folder-1",
            {"importEnc": "dynamic-token", "size": "10", "pid": "0"},
        )

        self.assertEqual(html, "<html>library</html>")
        request = self.session.post.call_args
        self.assertEqual(request.args[0], EXAM_PAPER_LIBRARY_URL)
        self.assertEqual(request.kwargs["params"], {
            "clazzid": "class-1",
            "courseid": "course-1",
            "taskid": "0",
            "ut": "t",
            "cpi": "cpi-1",
            "from": "",
        })
        self.assertEqual(request.kwargs["data"]["pid"], "folder-1")
        self.assertEqual(request.kwargs["data"]["importEnc"], "dynamic-token")
        self.assertEqual(request.kwargs["data"]["clazzid"], "class-1")
        self.assertEqual(request.kwargs["timeout"], 20)

    def test_folder_request_requires_class_and_folder_ids(self):
        with self.assertRaisesRegex(ValueError, "班级或文件夹参数缺失"):
            fetch_exam_paper_library_folder_html(
                self.session,
                {"courseid": "course-1", "cpi": "cpi-1"},
                "",
                "folder-1",
                {},
            )
        self.session.post.assert_not_called()

    def test_renames_paper_with_current_course_context(self):
        self.response.json.return_value = {
            "msg": "更新标题成功!",
            "status": True,
        }

        result = rename_exam_paper(
            self.session,
            {"courseid": "course-1", "cpi": "cpi-1", "ut": "t"},
            "class-1",
            "paper-1",
            "新试卷名称",
        )

        self.assertEqual(
            result, {"status": True, "msg": "更新标题成功!"}
        )
        request = self.session.post.call_args
        self.assertEqual(request.args[0], EXAM_PAPER_RENAME_URL)
        self.assertEqual(request.kwargs["data"], {
            "courseid": "course-1",
            "clazzid": "class-1",
            "cpi": "cpi-1",
            "ut": "t",
            "paperid": "paper-1",
            "title": "新试卷名称",
            "randomPaperRenameSync": "0",
        })
        self.assertIn(
            "clazzid=class-1",
            request.kwargs["headers"]["Referer"],
        )
        self.assertEqual(request.kwargs["timeout"], 20)

    def test_rename_requires_course_class_paper_and_title(self):
        with self.assertRaisesRegex(ValueError, "参数缺失"):
            rename_exam_paper(
                self.session,
                {"courseid": "course-1", "cpi": "cpi-1"},
                "",
                "paper-1",
                "新试卷名称",
            )
        self.session.post.assert_not_called()

    def test_rename_rejects_invalid_json_response(self):
        self.response.json.side_effect = ValueError("invalid json")

        with self.assertRaisesRegex(RuntimeError, "无效 JSON"):
            rename_exam_paper(
                self.session,
                {"courseid": "course-1", "cpi": "cpi-1"},
                "class-1",
                "paper-1",
                "新试卷名称",
            )

    def test_copies_paper_into_current_folder(self):
        self.response.json.return_value = {
            "msg": "复制成功",
            "newPaperId": "paper-copy",
            "status": True,
        }

        result = copy_exam_paper(
            self.session,
            {"courseid": "course-1", "cpi": "cpi-1", "ut": "t"},
            "class-1",
            "folder-1",
            "paper-1",
        )

        self.assertEqual(result, {
            "status": True,
            "msg": "复制成功",
            "newPaperId": "paper-copy",
        })
        request = self.session.post.call_args
        self.assertEqual(request.args[0], EXAM_PAPER_COPY_URL)
        self.assertEqual(request.kwargs["data"], {
            "courseid": "course-1",
            "clazzid": "class-1",
            "cpi": "cpi-1",
            "ut": "t",
            "pid": "folder-1",
            "paperid": "paper-1",
        })
        self.assertIn(
            "clazzid=class-1",
            request.kwargs["headers"]["Referer"],
        )

    def test_copy_defaults_destination_to_root_and_requires_context(self):
        self.response.json.return_value = {"status": True}

        copy_exam_paper(
            self.session,
            {"courseid": "course-1", "cpi": "cpi-1"},
            "class-1",
            "",
            "paper-1",
        )
        self.assertEqual(
            self.session.post.call_args.kwargs["data"]["pid"], "0"
        )

        self.session.post.reset_mock()
        with self.assertRaisesRegex(ValueError, "参数缺失"):
            copy_exam_paper(
                self.session,
                {"courseid": "course-1", "cpi": "cpi-1"},
                "",
                "0",
                "paper-1",
            )
        self.session.post.assert_not_called()

    def test_deletes_paper_with_required_status_and_context(self):
        self.response.json.return_value = {
            "msg": "操作成功",
            "status": True,
        }

        result = delete_exam_paper(
            self.session,
            {"courseid": "course-1", "cpi": "cpi-1", "ut": "t"},
            "class-1",
            "paper-1",
        )

        self.assertEqual(result, {"status": True, "msg": "操作成功"})
        request = self.session.post.call_args
        self.assertEqual(request.args[0], EXAM_PAPER_DELETE_URL)
        self.assertEqual(request.kwargs["params"], {
            "courseid": "course-1",
            "clazzid": "class-1",
            "cpi": "cpi-1",
            "ut": "t",
            "status": "2",
        })
        self.assertEqual(request.kwargs["data"], {
            "courseid": "course-1",
            "clazzid": "class-1",
            "cpi": "cpi-1",
            "ut": "t",
            "status": "2",
            "paperids": "paper-1",
        })

    def test_delete_requires_course_class_and_paper(self):
        with self.assertRaisesRegex(ValueError, "参数缺失"):
            delete_exam_paper(
                self.session,
                {"courseid": "course-1", "cpi": "cpi-1"},
                "class-1",
                "",
            )
        self.session.post.assert_not_called()

    def test_fetches_exam_paper_destination_folders(self):
        self.response.json.return_value = [
            {"children": False, "id": 101, "name": "目标文件夹"}
        ]

        folders = fetch_exam_paper_folders(
            self.session,
            {"courseid": "course-1", "cpi": "cpi-1", "ut": "t"},
            "class-1",
        )

        self.assertEqual(folders, [
            {"id": "101", "name": "目标文件夹", "children": False}
        ])
        request = self.session.get.call_args
        self.assertEqual(request.args[0], EXAM_PAPER_FOLDER_LIST_URL)
        self.assertEqual(request.kwargs["params"], {
            "pid": "0",
            "courseid": "course-1",
            "clazzid": "class-1",
            "cpi": "cpi-1",
            "ut": "t",
        })

    def test_moves_exam_paper_to_selected_folder(self):
        self.response.json.return_value = {
            "msg": "移动成功",
            "status": True,
        }

        result = move_exam_paper(
            self.session,
            {"courseid": "course-1", "cpi": "cpi-1", "ut": "t"},
            "class-1",
            "folder-1",
            "paper-1",
        )

        self.assertEqual(result, {"status": True, "msg": "移动成功"})
        request = self.session.get.call_args
        self.assertEqual(request.args[0], EXAM_PAPER_MOVE_URL)
        self.assertEqual(request.kwargs["params"], {
            "courseid": "course-1",
            "clazzid": "class-1",
            "cpi": "cpi-1",
            "ut": "t",
            "pid": "folder-1",
            "type": "1",
            "ids": "paper-1",
        })

    def test_move_requires_course_class_and_paper(self):
        with self.assertRaisesRegex(ValueError, "参数缺失"):
            move_exam_paper(
                self.session,
                {"courseid": "course-1", "cpi": "cpi-1"},
                "class-1",
                "folder-1",
                "",
            )
        self.session.get.assert_not_called()


if __name__ == "__main__":
    unittest.main()
