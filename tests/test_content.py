from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from cloudlearn.content.loader import CatalogManager, load_catalog
from cloudlearn.content.markdown import pygments_css, render_document, split_front_matter
from cloudlearn.content.models import QuestionData, auto_id, split_order


def test_loads_course_structure(catalog):
    course = catalog.courses["test"]
    assert [m.id for m in course.modules] == ["basics"]
    assert [le.id for le in course.lessons] == ["basics/one"]
    assert course.lab("hello") is not None
    lesson = course.lessons[0]
    assert lesson.item_ids[0] == "test:pre-1"
    assert len(lesson.item_ids) == 2  # question + card
    assert len(lesson.reflect_ids) == 1
    assert len(course.modules[0].bank_item_ids) == 15
    assert catalog.items["test:a-0"].domain == "alpha"
    # module domain is inherited by lesson items
    assert catalog.items["test:pre-1"].domain == "alpha"


def test_scaffolded_course_is_valid(catalog):
    course = catalog.courses["scaffolded"]
    assert course.labs and course.lessons and course.meta.exam


def test_rendering_uses_block_placeholders(catalog):
    lesson = catalog.courses["test"].lessons[0]
    rendered = render_document(lesson.body, lesson.block_ids)
    assert 'data-cl-block="question" data-cl-id="test:pre-1"' in rendered.html
    assert 'data-cl-block="reflect"' in rendered.html


def test_question_answer_letters_and_validation():
    q = QuestionData.model_validate({"prompt": "p", "type": "multi", "choices": ["a", "b", "c"], "answer": ["A", "C"]})
    assert q.correct_indices == [0, 2]
    tf = QuestionData.model_validate({"prompt": "p", "type": "truefalse", "answer": False})
    assert tf.correct_indices == [1]
    with pytest.raises(ValidationError):
        QuestionData.model_validate({"prompt": "p", "choices": ["a", "b"], "answer": ["A", "B"]})  # single w/ two
    with pytest.raises(ValidationError):
        QuestionData.model_validate({"prompt": "p", "choices": ["a", "b"], "answer": "D"})


def test_errors_are_collected_not_raised(tmp_path: Path):
    course = tmp_path / "broken"
    module = course / "knowledge" / "m"
    module.mkdir(parents=True)
    (course / "course.yaml").write_text("title: Broken\n")
    (module / "bad.md").write_text("---\ntitle: Bad\npretest: [missing]\n---\n```question\nprompt: x\n```\n")
    catalog = load_catalog([tmp_path])
    assert "broken" in catalog.courses
    messages = " ".join(str(e) for e in catalog.errors)
    assert "choice questions need at least two choices" in messages
    assert "pretest 'missing'" in messages


def test_duplicate_ids_are_reported(tmp_path: Path):
    course = tmp_path / "dup"
    module = course / "knowledge" / "m"
    module.mkdir(parents=True)
    (course / "course.yaml").write_text("title: Dup\n")
    (module / "cards.yaml").write_text("- {front: same, back: a}\n- {front: same, back: b}\n")
    catalog = load_catalog([tmp_path])
    assert any("duplicate item id" in str(e) for e in catalog.errors)
    assert len(catalog.courses["dup"].items) == 1


def test_helpers():
    assert split_order("02-networking") == (2, "networking")
    assert split_order("intro") == (10_000, "intro")
    assert auto_id("q", "Hello   World") == auto_id("q", "hello world")
    meta, body = split_front_matter("---\ntitle: X\n---\nBody")
    assert meta == {"title": "X"} and body == "Body"


def test_catalog_manager_reloads_on_change(course_root: Path):
    manager = CatalogManager([course_root], reload_interval=0.0001)
    first = manager.get()
    lesson = course_root / "test" / "knowledge" / "01-basics" / "02-two.md"
    lesson.write_text("---\ntitle: Two\n---\nHello\n")
    second = manager.get()
    assert second is not first
    assert [le.id for le in second.courses["test"].lessons] == ["basics/one", "basics/two"]


def test_images_and_code_follow_the_theme():
    html = render_document(
        "![VPC](vpc-dark.png#dark-only) ![VPC](vpc.png#light-only)\n\n```json\n{}\n```\n",
        asset_base="/course-assets/aws/knowledge/01-vpc",
    ).html
    # the fragment survives the asset rewrite: the stylesheet hides each image in the other theme
    assert 'src="/course-assets/aws/knowledge/01-vpc/vpc-dark.png#dark-only"' in html
    assert 'src="/course-assets/aws/knowledge/01-vpc/vpc.png#light-only"' in html
    assert "<span>JSON</span>" in html
    css = pygments_css()
    # explicit choices, and "System" (no data-theme attribute) in both OS modes
    for scope in (':root[data-theme="light"]', ':root[data-theme="dark"]', ":root:not([data-theme])"):
        assert f"{scope} .highlight .s" in css
    assert css.count("@media (prefers-color-scheme:") == 2
    # code blocks take their background from the app theme, not from the Pygments style
    assert ".highlight {" not in css

