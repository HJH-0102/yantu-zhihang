import pytest

from app.services.question_bank_importer import (
    complete_source_questions,
    bundled_question_bank_path,
    parse_question_bank_markdown,
)


@pytest.mark.skipif(not bundled_question_bank_path().is_file(), reason="Optional curated question bank is not distributed")
def test_bundled_question_bank_is_complete_and_unique() -> None:
    source = bundled_question_bank_path().read_text(encoding="utf-8")
    parsed = parse_question_bank_markdown(source)
    questions = complete_source_questions(parsed)

    assert len(parsed) == 79
    assert sum(item.kind == "single_choice" for item in parsed) == 40
    assert sum(item.kind == "short_answer" for item in parsed) == 39
    assert len({item.stem for item in questions}) == 79
    assert all(len(item.options) == 4 for item in questions if item.kind == "single_choice")
    assert all(not item.options for item in questions if item.kind == "short_answer")
    assert all(item.explanation for item in questions)
