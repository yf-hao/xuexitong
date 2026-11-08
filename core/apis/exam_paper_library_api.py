import json
from urllib.parse import urlencode


EXAM_PAPER_LIBRARY_URL = (
    "https://mooc2-gray.chaoxing.com/mooc2-ans/exam/paperlist"
)
EXAM_PAPER_RENAME_URL = (
    "https://mooc2-gray.chaoxing.com/mooc2-ans/exam/update-exampaper-title"
)
EXAM_PAPER_COPY_URL = (
    "https://mooc2-gray.chaoxing.com/mooc2-ans/exam/copypaper"
)
EXAM_PAPER_DELETE_URL = (
    "https://mooc2-gray.chaoxing.com/mooc2-ans/exam/deletepaper"
)
EXAM_PAPER_FOLDER_LIST_URL = (
    "https://mooc2-gray.chaoxing.com/mooc2-ans/exam/getfolderlist"
)
EXAM_PAPER_MOVE_URL = (
    "https://mooc2-gray.chaoxing.com/mooc2-ans/exam/updatepid"
)
EXAM_TEST_URL = "https://mooc2-gray.chaoxing.com/mooc2-ans/exam/test"
EXAM_PUBLISH_OBJECTS_URL = (
    "https://mooc2-gray.chaoxing.com/mooc2-ans/exam/test/getpushobject"
)
EXAM_PUBLISH_URL = (
    "https://mooc2-gray.chaoxing.com/mooc2-ans/exam/test/publish"
)


def publish_exam_paper(
    session,
    course_params,
    page_class_id,
    paper_id,
    score,
    form_data,
):
    if session is None:
        raise ValueError("登录会话不可用，无法发布")
    course_id, cpi, ut = _course_context(course_params)
    page_class_id = str(page_class_id or "-1").strip()
    paper_id = str(paper_id or "").strip()
    if not course_id or not cpi or not paper_id:
        raise ValueError("课程或试卷参数缺失，无法发布")

    data = dict(form_data or {})
    publish_objects = data.get("publishObj")
    try:
        parsed_objects = json.loads(publish_objects)
    except (TypeError, ValueError) as exc:
        raise ValueError("发放对象参数无效，无法发布") from exc
    if not isinstance(parsed_objects, list) or not parsed_objects:
        raise ValueError("请选择有效的发放对象")

    data.update({
        "courseid": course_id,
        "clazzid": page_class_id,
        "paperid": paper_id,
        "ut": ut,
        "cpi": cpi,
        "permissionPassword": str(data.get("permissionPassword") or ""),
        "permissionUuid": str(data.get("permissionUuid") or ""),
    })
    referer_params = {
        "taskid": "0",
        "clazzid": page_class_id,
        "courseid": course_id,
        "ut": ut,
        "cpi": cpi,
        "paperid": paper_id,
        "score": str(score or ""),
    }
    response = session.post(
        EXAM_PUBLISH_URL,
        data=data,
        headers={
            "Accept": "application/json, text/javascript, */*; q=0.01",
            "Content-Type": (
                "application/x-www-form-urlencoded; charset=UTF-8"
            ),
            "Origin": "https://mooc2-gray.chaoxing.com",
            "Referer": (
                f"{EXAM_TEST_URL}/topublish?"
                f"{urlencode(referer_params)}"
            ),
            "X-Requested-With": "XMLHttpRequest",
            "User-Agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/154.0.0.0 Safari/537.36"
            ),
        },
        timeout=20,
    )
    _validate_response(response)
    try:
        result = response.json()
    except ValueError as exc:
        raise RuntimeError("试卷发布接口返回了无效 JSON") from exc

    if not isinstance(result, dict):
        raise RuntimeError("试卷发布接口返回了无效结果")
    if result.get("permissionPasswordRequired"):
        return {
            "status": "permissionPasswordRequired",
            "msg": str(result.get("msg") or ""),
        }

    status = str(result.get("status") or "")
    if status not in {"success", "repeatSend", "error"}:
        raise RuntimeError("试卷发布接口返回了未知状态")
    return {
        "status": status,
        "msg": str(result.get("msg") or ""),
    }


def fetch_exam_publish_students(
    session, course_params, class_id, group_id=0
):
    course_id, cpi, ut = _course_context(course_params)
    class_id = str(class_id or "").strip()
    group_id = str(group_id or "0").strip()
    if not course_id or not cpi or not class_id:
        raise ValueError("课程或班级参数缺失，无法获取发放对象")

    params = {
        "courseid": course_id,
        "clazzid": class_id,
        "groupId": group_id,
        "cpi": cpi,
        "ut": ut,
    }
    referer_params = {
        "taskid": "0",
        "clazzid": class_id,
        "courseid": course_id,
        "ut": ut,
        "cpi": cpi,
    }
    response = session.get(
        EXAM_PUBLISH_OBJECTS_URL,
        params=params,
        headers={
            "Accept": "application/json, text/javascript, */*; q=0.01",
            "Referer": (
                f"{EXAM_TEST_URL}/topublish?"
                f"{urlencode(referer_params)}"
            ),
            "X-Requested-With": "XMLHttpRequest",
            "User-Agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/154.0.0.0 Safari/537.36"
            ),
        },
        timeout=20,
    )
    _validate_response(response)
    try:
        result = response.json()
    except ValueError as exc:
        raise RuntimeError("发放对象接口返回了无效 JSON") from exc

    if not isinstance(result, dict) or not isinstance(
        result.get("personData"), list
    ):
        raise RuntimeError("发放对象接口返回了无效结果")

    students = []
    for student in result["personData"]:
        if not isinstance(student, dict):
            raise RuntimeError("发放对象接口返回了无效学生数据")
        person_id = str(student.get("personId") or "").strip()
        name = str(student.get("userName") or "").strip()
        alias_name = str(student.get("aliasName") or "").strip()
        login_name = str(student.get("loginName") or "").strip()
        if not person_id or not (name or alias_name or login_name):
            raise RuntimeError("发放对象接口返回了不完整的学生数据")
        students.append({
            "person_id": person_id,
            "name": name or alias_name or login_name,
            "alias_name": alias_name,
            "login_name": login_name,
        })
    return students


def fetch_exam_paper_library_html(session, course_params):
    course_id, cpi, ut = _course_context(course_params)
    if not course_id or not cpi:
        raise ValueError("课程参数缺失，无法加载试卷库")

    params = {
        "clazzid": "-1",
        "courseid": course_id,
        "ut": ut,
        "cpi": cpi,
        "topicid": "0",
        "perspectiveType": "0",
    }
    referer = f"{EXAM_TEST_URL}?{urlencode(params)}"
    response = session.get(
        EXAM_PAPER_LIBRARY_URL,
        params=params,
        headers={
            "Accept": (
                "text/html,application/xhtml+xml,application/xml;q=0.9,"
                "image/avif,image/webp,image/apng,*/*;q=0.8"
            ),
            "Accept-Language": "zh-CN,zh;q=0.9,en-US;q=0.8,en;q=0.7",
            "Cache-Control": "no-cache",
            "Pragma": "no-cache",
            "Referer": referer,
            "User-Agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/154.0.0.0 Safari/537.36"
            ),
        },
        timeout=20,
    )
    return _validate_response(response)


def fetch_exam_paper_library_folder_html(
    session, course_params, class_id, folder_id, form_fields
):
    course_id, cpi, ut = _course_context(course_params)
    class_id = str(class_id or "").strip()
    folder_id = str(folder_id or "").strip()
    if not course_id or not cpi:
        raise ValueError("课程参数缺失，无法打开试卷文件夹")
    if not class_id or not folder_id:
        raise ValueError("班级或文件夹参数缺失，无法打开试卷文件夹")

    params = {
        "clazzid": class_id,
        "courseid": course_id,
        "taskid": "0",
        "ut": ut,
        "cpi": cpi,
        "from": "",
    }
    data = dict(form_fields or {})
    data.update({
        "courseid": course_id,
        "clazzid": class_id,
        "cpi": cpi,
        "ut": ut,
        "start": "0",
        "size": str(data.get("size") or "10"),
        "isCustomPaper": "false",
        "pid": folder_id,
        "status": "0",
        "sw": str(data.get("sw") or ""),
        "topicid": "0",
        "perspectiveType": "0",
    })
    referer_params = {
        "clazzid": class_id,
        "courseid": course_id,
        "ut": ut,
        "cpi": cpi,
        "topicid": "0",
        "perspectiveType": "0",
    }
    response = session.post(
        EXAM_PAPER_LIBRARY_URL,
        params=params,
        data=data,
        headers={
            "Accept": (
                "text/html,application/xhtml+xml,application/xml;q=0.9,"
                "image/avif,image/webp,image/apng,*/*;q=0.8"
            ),
            "Accept-Language": "zh-CN,zh;q=0.9,en-US;q=0.8,en;q=0.7",
            "Cache-Control": "no-cache",
            "Content-Type": "application/x-www-form-urlencoded",
            "Origin": "https://mooc2-gray.chaoxing.com",
            "Pragma": "no-cache",
            "Referer": (
                f"{EXAM_PAPER_LIBRARY_URL}?{urlencode(referer_params)}"
            ),
            "User-Agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/154.0.0.0 Safari/537.36"
            ),
        },
        timeout=20,
    )
    return _validate_response(response)


def rename_exam_paper(session, course_params, class_id, paper_id, title):
    course_id, cpi, ut = _course_context(course_params)
    class_id = str(class_id or "").strip()
    paper_id = str(paper_id or "").strip()
    title = str(title or "").strip()
    if not course_id or not cpi or not class_id or not paper_id or not title:
        raise ValueError("课程、班级、试卷或标题参数缺失，无法重命名")

    page_params = {
        "clazzid": class_id,
        "courseid": course_id,
        "taskid": "0",
        "ut": ut,
        "cpi": cpi,
        "from": "",
    }
    data = {
        "courseid": course_id,
        "clazzid": class_id,
        "cpi": cpi,
        "ut": ut,
        "paperid": paper_id,
        "title": title,
        "randomPaperRenameSync": "0",
    }
    response = session.post(
        EXAM_PAPER_RENAME_URL,
        data=data,
        headers={
            "Accept": "application/json, text/javascript, */*; q=0.01",
            "Content-Type": (
                "application/x-www-form-urlencoded; charset=UTF-8"
            ),
            "Origin": "https://mooc2-gray.chaoxing.com",
            "Referer": (
                f"{EXAM_PAPER_LIBRARY_URL}?{urlencode(page_params)}"
            ),
            "X-Requested-With": "XMLHttpRequest",
            "User-Agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/154.0.0.0 Safari/537.36"
            ),
        },
        timeout=20,
    )
    _validate_response(response)
    try:
        result = response.json()
    except ValueError as exc:
        raise RuntimeError("试卷重命名接口返回了无效 JSON") from exc

    if not isinstance(result, dict) or not isinstance(
        result.get("status"), bool
    ):
        raise RuntimeError("试卷重命名接口返回了无效结果")
    return {
        "status": result["status"],
        "msg": str(result.get("msg") or ""),
    }


def copy_exam_paper(
    session, course_params, class_id, folder_id, paper_id
):
    course_id, cpi, ut = _course_context(course_params)
    class_id = str(class_id or "").strip()
    folder_id = str(folder_id or "0").strip()
    paper_id = str(paper_id or "").strip()
    if not course_id or not cpi or not class_id or not paper_id:
        raise ValueError("课程、班级或试卷参数缺失，无法复制")

    page_params = {
        "clazzid": class_id,
        "courseid": course_id,
        "taskid": "0",
        "ut": ut,
        "cpi": cpi,
        "from": "",
    }
    data = {
        "courseid": course_id,
        "clazzid": class_id,
        "cpi": cpi,
        "ut": ut,
        "pid": folder_id,
        "paperid": paper_id,
    }
    response = session.post(
        EXAM_PAPER_COPY_URL,
        data=data,
        headers={
            "Accept": "application/json, text/javascript, */*; q=0.01",
            "Content-Type": (
                "application/x-www-form-urlencoded; charset=UTF-8"
            ),
            "Origin": "https://mooc2-gray.chaoxing.com",
            "Referer": (
                f"{EXAM_PAPER_LIBRARY_URL}?{urlencode(page_params)}"
            ),
            "X-Requested-With": "XMLHttpRequest",
            "User-Agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/154.0.0.0 Safari/537.36"
            ),
        },
        timeout=20,
    )
    _validate_response(response)
    try:
        result = response.json()
    except ValueError as exc:
        raise RuntimeError("试卷复制接口返回了无效 JSON") from exc

    if not isinstance(result, dict) or not isinstance(
        result.get("status"), bool
    ):
        raise RuntimeError("试卷复制接口返回了无效结果")
    return {
        "status": result["status"],
        "msg": str(result.get("msg") or ""),
        "newPaperId": result.get("newPaperId"),
    }


def delete_exam_paper(session, course_params, class_id, paper_id):
    course_id, cpi, ut = _course_context(course_params)
    class_id = str(class_id or "").strip()
    paper_id = str(paper_id or "").strip()
    if not course_id or not cpi or not class_id or not paper_id:
        raise ValueError("课程、班级或试卷参数缺失，无法删除")

    page_params = {
        "clazzid": class_id,
        "courseid": course_id,
        "taskid": "0",
        "ut": ut,
        "cpi": cpi,
        "from": "",
    }
    request_params = {
        "courseid": course_id,
        "clazzid": class_id,
        "cpi": cpi,
        "ut": ut,
        "status": "2",
    }
    data = {
        "courseid": course_id,
        "clazzid": class_id,
        "cpi": cpi,
        "ut": ut,
        "status": "2",
        "paperids": paper_id,
    }
    response = session.post(
        EXAM_PAPER_DELETE_URL,
        params=request_params,
        data=data,
        headers={
            "Accept": "application/json, text/javascript, */*; q=0.01",
            "Content-Type": (
                "application/x-www-form-urlencoded; charset=UTF-8"
            ),
            "Origin": "https://mooc2-gray.chaoxing.com",
            "Referer": (
                f"{EXAM_PAPER_LIBRARY_URL}?{urlencode(page_params)}"
            ),
            "X-Requested-With": "XMLHttpRequest",
            "User-Agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/154.0.0.0 Safari/537.36"
            ),
        },
        timeout=20,
    )
    _validate_response(response)
    try:
        result = response.json()
    except ValueError as exc:
        raise RuntimeError("试卷删除接口返回了无效 JSON") from exc

    if not isinstance(result, dict) or not isinstance(
        result.get("status"), bool
    ):
        raise RuntimeError("试卷删除接口返回了无效结果")
    return {
        "status": result["status"],
        "msg": str(result.get("msg") or ""),
    }


def fetch_exam_paper_folders(session, course_params, class_id, parent_id=0):
    course_id, cpi, ut = _course_context(course_params)
    class_id = str(class_id or "").strip()
    parent_id = str(parent_id or "0").strip()
    if not course_id or not cpi or not class_id:
        raise ValueError("课程或班级参数缺失，无法获取文件夹")

    page_params = {
        "clazzid": class_id,
        "courseid": course_id,
        "taskid": "0",
        "ut": ut,
        "cpi": cpi,
        "from": "",
    }
    response = session.get(
        EXAM_PAPER_FOLDER_LIST_URL,
        params={
            "pid": parent_id,
            "courseid": course_id,
            "clazzid": class_id,
            "cpi": cpi,
            "ut": ut,
        },
        headers={
            "Accept": "application/json, text/javascript, */*; q=0.01",
            "Referer": (
                f"{EXAM_PAPER_LIBRARY_URL}?{urlencode(page_params)}"
            ),
            "X-Requested-With": "XMLHttpRequest",
            "User-Agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/154.0.0.0 Safari/537.36"
            ),
        },
        timeout=20,
    )
    _validate_response(response)
    try:
        folders = response.json()
    except ValueError as exc:
        raise RuntimeError("文件夹列表接口返回了无效 JSON") from exc

    if not isinstance(folders, list):
        raise RuntimeError("文件夹列表接口返回了无效结果")

    normalized_folders = []
    for folder in folders:
        if not isinstance(folder, dict):
            raise RuntimeError("文件夹列表接口返回了无效结果")
        folder_id = str(folder.get("id") or "").strip()
        name = str(folder.get("name") or "").strip()
        if not folder_id or not name:
            raise RuntimeError("文件夹列表接口返回了无效结果")
        normalized_folders.append({
            "id": folder_id,
            "name": name,
            "children": bool(folder.get("children")),
        })
    return normalized_folders


def move_exam_paper(
    session, course_params, class_id, folder_id, paper_id
):
    course_id, cpi, ut = _course_context(course_params)
    class_id = str(class_id or "").strip()
    folder_id = str(folder_id or "0").strip()
    paper_id = str(paper_id or "").strip()
    if not course_id or not cpi or not class_id or not paper_id:
        raise ValueError("课程、班级或试卷参数缺失，无法移动")

    page_params = {
        "clazzid": class_id,
        "courseid": course_id,
        "taskid": "0",
        "ut": ut,
        "cpi": cpi,
        "from": "",
    }
    params = {
        "courseid": course_id,
        "clazzid": class_id,
        "cpi": cpi,
        "ut": ut,
        "pid": folder_id,
        "type": "1",
        "ids": paper_id,
    }
    response = session.get(
        EXAM_PAPER_MOVE_URL,
        params=params,
        headers={
            "Accept": "application/json, text/javascript, */*; q=0.01",
            "Referer": (
                f"{EXAM_PAPER_LIBRARY_URL}?{urlencode(page_params)}"
            ),
            "X-Requested-With": "XMLHttpRequest",
            "User-Agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/154.0.0.0 Safari/537.36"
            ),
        },
        timeout=20,
    )
    _validate_response(response)
    try:
        result = response.json()
    except ValueError as exc:
        raise RuntimeError("试卷移动接口返回了无效 JSON") from exc

    if not isinstance(result, dict) or not isinstance(
        result.get("status"), bool
    ):
        raise RuntimeError("试卷移动接口返回了无效结果")
    return {
        "status": result["status"],
        "msg": str(result.get("msg") or ""),
    }


def _course_context(course_params):
    course_params = course_params or {}
    course_id = str(
        course_params.get("courseid") or course_params.get("courseId") or ""
    ).strip()
    cpi = str(course_params.get("cpi") or "").strip()
    ut = str(course_params.get("ut") or "")
    return course_id, cpi, ut


def _validate_response(response):
    response.raise_for_status()
    response_url = str(getattr(response, "url", "") or "").lower()
    if "passport2.chaoxing.com" in response_url:
        raise RuntimeError("登录状态已失效，请重新登录")
    return response.text or ""
