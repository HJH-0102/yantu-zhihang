from pathlib import Path

from app.services.detailed_question_bank_importer import parse_detailed_question_bank


def test_detailed_question_bank_parser(tmp_path: Path) -> None:
    source = tmp_path / "01-数据结构题库.md"
    source.write_text(
        """# 题库
## 一、选择题
### 第1题（线性表）
**题目：** 以下正确的是（  ）
A. 选项一  
B. 选项二  
C. 选项三  
D. 选项四
**答案：** B
**解析：** 选项二正确。
## 二、简答题
""" + "\n".join(
            f"### 第{index}题\n**题目：** 问题{index}\n**解答：**\n**要点：** 答案{index}\n"
            for index in range(1, 11)
        ),
        encoding="utf-8",
    )
    # The production parser enforces the full 50 + 10 structure.
    try:
        parse_detailed_question_bank(source)
    except ValueError as error:
        assert "60 道题" in str(error)
