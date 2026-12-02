from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup


EXAM_SAFE_PASSWORD_URL = (
    "https://mooc2-gray.chaoxing.com/mooc2-ans/tcm/keep/safe"
)


class ExamSafePasswordError(RuntimeError):
    pass


def is_exam_safe_password_page(html):
    soup = BeautifulSoup(html or "", "lxml")
    title = soup.title.get_text(strip=True) if soup.title else ""
    password_input = soup.select_one(
        ".checkPop input#password[type='password']"
    )
    heading = soup.select_one(".checkPop .popHead")
    return (
        title == "安全验证"
        and password_input is not None
        and heading is not None
        and "验证考试安全口令" in heading.get_text(" ", strip=True)
    )


def verify_exam_safe_password(
    session, course_id, cpi, password, referer=""
):
    course_id = str(course_id or "").strip()
    cpi = str(cpi or "").strip()
    password = str(password or "")
    if session is None:
        raise ValueError("登录会话不可用，无法验证安全口令")
    if not course_id or not cpi:
        raise ValueError("课程参数缺失，无法验证安全口令")
    if not password:
        raise ValueError("请输入安全口令")

    response = session.post(
        EXAM_SAFE_PASSWORD_URL,
        data={
            "courseId": course_id,
            "cpi": cpi,
            "password": password,
        },
        headers={
            "Accept": "application/json, text/javascript, */*; q=0.01",
            "Content-Type": (
                "application/x-www-form-urlencoded; charset=UTF-8"
            ),
            "Origin": "https://mooc2-gray.chaoxing.com",
            "Referer": referer or "https://mooc2-gray.chaoxing.com/",
            "X-Requested-With": "XMLHttpRequest",
            "User-Agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/154.0.0.0 Safari/537.36"
            ),
        },
        timeout=20,
    )
    response.raise_for_status()
    try:
        result = response.json()
    except (AttributeError, ValueError) as exc:
        raise RuntimeError("安全口令验证接口返回了无效 JSON") from exc

    if not isinstance(result, dict) or not isinstance(result.get("status"), bool):
        raise RuntimeError("安全口令验证接口返回了无效结果")
    if not result["status"]:
        message = str(result.get("msg") or "").strip()
        raise ExamSafePasswordError(message or "安全口令验证失败")

    redirect_url = str(result.get("url") or "").strip()
    if not redirect_url:
        return ""
    target_url = urljoin(EXAM_SAFE_PASSWORD_URL, redirect_url)
    target = urlsplit(target_url)
    origin = urlsplit(EXAM_SAFE_PASSWORD_URL)
    if (
        target.scheme != "https"
        or target.netloc.lower() != origin.netloc.lower()
        or target.username is not None
        or target.password is not None
    ):
        raise RuntimeError("安全口令验证返回了无效跳转地址")
    return target_url
