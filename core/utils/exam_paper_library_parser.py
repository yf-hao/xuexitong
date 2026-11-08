from dataclasses import dataclass

from bs4 import BeautifulSoup


@dataclass(frozen=True)
class ExamPaperLibraryItem:
    paper_id: str
    title: str
    is_folder: bool
    random_info: str
    question_count: str
    total_score: str
    difficulty: str
    creator: str
    publish_count: str


def _text(node):
    return node.get_text(" ", strip=True) if node else ""


def parse_exam_paper_library_form_fields(html):
    soup = BeautifulSoup(html or "", "lxml")
    form = soup.select_one("#qform")
    if not form:
        return {}
    return {
        str(field.get("name")): str(field.get("value") or "")
        for field in form.select("input[type=hidden][name]")
    }


def parse_exam_paper_library_html(html):
    soup = BeautifulSoup(html or "", "lxml")
    items = []
    for row in soup.select("div.dataCon.paperlist div.dataBody > ul.dataBody_td"):
        paper_id = str(row.get("data") or "").strip()
        title_node = row.select_one("li.dataBody_name .rename_title")
        title = (
            str(title_node.get("title") or "").strip()
            or _text(title_node)
        )
        if not paper_id and not title:
            continue

        is_folder = bool(row.select_one("li.dataBody_name .dataBody_text_file"))
        random_info = _text(row.select_one(".randomCon .random"))
        read_cells = row.select("li.dataBody_read")
        down_cells = row.select("li.dataBody_down")

        items.append(ExamPaperLibraryItem(
            paper_id=paper_id,
            title=title or "未命名试卷",
            is_folder=is_folder,
            random_info=random_info,
            question_count=(
                "---" if is_folder
                else _text(read_cells[0]) if read_cells else ""
            ),
            total_score=(
                "---" if is_folder
                else _text(read_cells[1]) if len(read_cells) > 1 else ""
            ),
            difficulty=(
                "---" if is_folder
                else _text(down_cells[0]) if down_cells else ""
            ),
            creator=(
                _text(down_cells[2]) if is_folder and len(down_cells) > 2
                else "---" if is_folder
                else _text(down_cells[1]) if len(down_cells) > 1 else ""
            ),
            publish_count=(
                "---" if is_folder
                else _text(down_cells[2]) if len(down_cells) > 2 else ""
            ),
        ))
    return items
