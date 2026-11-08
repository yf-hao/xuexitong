import unittest

from core.utils.exam_paper_library_parser import (
    parse_exam_paper_library_form_fields,
    parse_exam_paper_library_html,
)


class ExamPaperLibraryParserTests(unittest.TestCase):
    def test_extracts_hidden_folder_request_fields(self):
        html = """
        <form id="qform">
          <input type="hidden" name="pid" value="0">
          <input type="hidden" name="importEnc" value="dynamic-token">
          <input type="text" name="search" value="ignored">
        </form>
        """

        self.assertEqual(
            parse_exam_paper_library_form_fields(html),
            {"pid": "0", "importEnc": "dynamic-token"},
        )

    def test_parses_paper_rows_and_ignores_hidden_actions(self):
        html = """
        <div class="dataCon paperlist">
          <div class="dataBody">
            <ul class="dataBody_td" data="paper-1" type="1">
              <li class="dataBody_check"></li>
              <li class="dataBody_name">
                <a class="rename_title" title="示例试卷">示例试卷</a>
                <div class="randomCon">
                  <span class="random">随机: 3套</span>
                  <div class="tipsCon">试卷套数: 3套</div>
                </div>
              </li>
              <li class="dataBody_read">12</li>
              <li class="dataBody_read">100.0</li>
              <li class="dataBody_down">中</li>
              <li class="dataBody_down">教师</li>
              <li class="dataBody_down">3</li>
              <li class="dataBody_time">
                2026-01-02 10:30
                <ul class="operate"><li>编辑</li></ul>
              </li>
            </ul>
          </div>
        </div>
        """

        items = parse_exam_paper_library_html(html)

        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].paper_id, "paper-1")
        self.assertEqual(items[0].title, "示例试卷")
        self.assertFalse(items[0].is_folder)
        self.assertEqual(items[0].random_info, "随机: 3套")
        self.assertEqual(items[0].question_count, "12")
        self.assertEqual(items[0].total_score, "100.0")
        self.assertEqual(items[0].difficulty, "中")
        self.assertEqual(items[0].creator, "教师")
        self.assertEqual(items[0].publish_count, "3")

    def test_folder_rows_do_not_shift_paper_metadata_columns(self):
        html = """
        <div class="dataCon paperlist">
          <div class="dataBody">
            <ul class="dataBody_td" data="folder-1">
              <li class="dataBody_disabled"></li>
              <li class="dataBody_file"></li>
              <li class="dataBody_name">
                <div class="dataBody_text_file">
                  <a class="rename_title" title="试卷文件夹">试卷文件夹</a>
                </div>
              </li>
              <li class="dataBody_read">---</li>
              <li class="dataBody_down">---</li>
              <li class="dataBody_down">---</li>
              <li class="dataBody_down">文件夹创建者</li>
              <li class="dataBody_time">---</li>
            </ul>
          </div>
        </div>
        """

        item = parse_exam_paper_library_html(html)[0]

        self.assertTrue(item.is_folder)
        self.assertEqual(item.title, "试卷文件夹")
        self.assertEqual(
            (
                item.question_count,
                item.total_score,
                item.difficulty,
                item.creator,
                item.publish_count,
            ),
            ("---", "---", "---", "文件夹创建者", "---"),
        )

    def test_empty_or_unrecognized_html_returns_no_items(self):
        self.assertEqual(parse_exam_paper_library_html(""), [])
        self.assertEqual(
            parse_exam_paper_library_html("<div>not a paper list</div>"), []
        )


if __name__ == "__main__":
    unittest.main()
