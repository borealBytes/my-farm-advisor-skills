"""Tests for packaging Row Crop Intelligence as a reusable My Farm Advisor skill."""

from __future__ import annotations

import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from src.config import (
    DEFAULT_FIELD_ID,
    DEFAULT_GROWING_YEAR,
    EXPECTED_FIELDS,
    FARM_DISPLAY_NAME,
    FARM_SLUG,
    GROWER_SLUG,
)
from src.data import clear_caches
from src.ui import DASHBOARD_VIEWS
from tests.fixture_builder import build_phase5_fixture_runtime

APP_DIR = Path(__file__).resolve().parents[1]
MY_FARM_ROOT = APP_DIR.parents[2]
REPO_ROOT = APP_DIR.parents[3]

GUIDE = APP_DIR / "GUIDE.md"
AGENTS = APP_DIR / "AGENTS.md"
APP_README = APP_DIR / "README.md"
SKILL_ROUTER = MY_FARM_ROOT / "SKILL.md"
SKILL_INDEX = MY_FARM_ROOT / "INDEX.md"
SKILL_README = MY_FARM_ROOT / "README.md"
DATA_PIPELINE_README = MY_FARM_ROOT / "data-pipeline" / "README.md"
ROOT_README = REPO_ROOT / "README.md"


def _plain(text: str) -> str:
    return re.sub(
        r"\s+",
        " ",
        text.replace(">", " ").replace("*", "").replace("`", ""),
    ).lower()


def _frontmatter(path: Path) -> dict[str, str]:
    text = path.read_text(encoding="utf-8")
    match = re.match(r"(?ms)\A---\s*\n(.*?)\n---\s*\n", text)
    if not match:
        raise AssertionError(f"missing YAML frontmatter in {path}")
    values: dict[str, str] = {}
    for line in match.group(1).splitlines():
        top = re.match(r"^([A-Za-z0-9_-]+):\s*(.*)$", line)
        if top:
            values[top.group(1)] = top.group(2).strip()
    return values


def _relative_markdown_targets(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8")
    targets = re.findall(r"!?\[[^\]]*\]\(([^)]+)\)", text)
    relative: list[str] = []
    for raw_target in targets:
        target = raw_target.strip().strip("<>")
        if not target or target.startswith(("#", "http://", "https://", "mailto:")):
            continue
        if re.match(r"^[A-Za-z][A-Za-z0-9+.-]*:", target):
            continue
        relative.append(target.split("#", 1)[0])
    return relative


class SkillDiscoveryTests(unittest.TestCase):
    def test_skill_docs_exist_with_valid_workflow_frontmatter(self) -> None:
        for path in (GUIDE, AGENTS, APP_README):
            self.assertTrue(path.is_file(), msg=str(path))
            self.assertGreater(path.stat().st_size, 0, msg=str(path))

        metadata = _frontmatter(GUIDE)
        self.assertEqual(metadata.get("name"), "row-crop-intelligence")
        self.assertTrue(metadata.get("description"))
        self.assertTrue(metadata.get("version"))
        self.assertTrue(metadata.get("author"))
        self.assertIn("streamlit", metadata.get("description", "").lower())

    def test_skill_docs_state_grower_scope_and_honest_limitations(self) -> None:
        guide = _plain(GUIDE.read_text(encoding="utf-8"))
        readme = _plain(APP_README.read_text(encoding="utf-8"))

        for token in (
            "grower-level",
            "all fields",
            "not the dashboard scope",
            "one configured iowa grower",
            "ia-grower",
            "iowa-demo-farm",
            "10 fields",
            "ia-r1",
            "ia-r10",
            "arbitrary grower selection is not implemented or tested",
            "do not claim tested multi-grower support",
        ):
            self.assertIn(token, guide)

        for token in (
            "grower-level",
            "across all fields",
            "not the dashboard scope",
            "one configured and tested iowa grower",
            "ia-grower",
            "iowa-demo-farm",
            "10 fields",
            "ia-r1",
            "ia-r10",
            "multi-grower selection is not implemented or tested",
        ):
            self.assertIn(token, readme)

    def test_skill_invocation_runtime_launch_and_validation_docs(self) -> None:
        guide = _plain(GUIDE.read_text(encoding="utf-8"))
        readme = _plain(APP_README.read_text(encoding="utf-8"))

        invocation = (
            "create the row crop intelligence dashboard for the configured "
            "iowa grower across all 10 fields"
        )
        self.assertIn(invocation, guide)
        self.assertIn(invocation, readme)
        self.assertIn(invocation, _plain(SKILL_README.read_text(encoding="utf-8")))

        for token in (
            "data_pipeline_data_root",
            "requirements.txt",
            "streamlit run app.py",
            "--server.port 8505",
            "http://127.0.0.1:8505/_stcore/health",
            "unittest discover -s tests -v",
            "./scripts/validate.sh",
            "repeatable and idempotent",
            "read-only",
            "never write",
            "reuse that running dashboard",
            "all seven views",
        ):
            self.assertIn(token, guide, msg=token)

        for token in (
            "data_pipeline_data_root",
            "requirements.txt",
            "streamlit run app.py",
            "unittest discover -s tests -v",
            "guide.md",
            "agents.md",
        ):
            self.assertIn(token, readme, msg=token)

    def test_skill_doc_relative_links_resolve(self) -> None:
        for doc in (GUIDE, AGENTS, APP_README):
            for target in _relative_markdown_targets(doc):
                resolved = (doc.parent / target).resolve(strict=False)
                self.assertTrue(
                    resolved.exists(),
                    msg=f"{doc.relative_to(REPO_ROOT)} -> {target}",
                )


class SkillRoutingTests(unittest.TestCase):
    def test_routing_docs_link_to_skill_guide(self) -> None:
        routing_targets = (
            (SKILL_ROUTER, "data-pipeline/apps/row-crop-intelligence/GUIDE.md"),
            (SKILL_INDEX, "data-pipeline/apps/row-crop-intelligence/GUIDE.md"),
            (SKILL_README, "data-pipeline/apps/row-crop-intelligence/GUIDE.md"),
            (DATA_PIPELINE_README, "apps/row-crop-intelligence/GUIDE.md"),
            (ROOT_README, "my-farm-advisor/data-pipeline/apps/row-crop-intelligence/GUIDE.md"),
        )
        for doc, target in routing_targets:
            text = doc.read_text(encoding="utf-8")
            self.assertIn(target, text, msg=str(doc.relative_to(REPO_ROOT)))
            self.assertTrue(
                (doc.parent / target).exists(),
                msg=f"{doc.relative_to(REPO_ROOT)} -> {target}",
            )
            self.assertIn(
                "grower-level",
                _plain(text),
                msg=str(doc.relative_to(REPO_ROOT)),
            )

    def test_routing_docs_describe_scope_without_multi_grower_claims(self) -> None:
        for doc in (
            SKILL_ROUTER,
            SKILL_INDEX,
            SKILL_README,
            DATA_PIPELINE_README,
        ):
            text = _plain(doc.read_text(encoding="utf-8"))
            self.assertIn("row crop intelligence", text)
            self.assertTrue(
                "not implemented" in text
                or "not yet implemented or tested" in text
                or "not yet tested" in text
                or "multi-grower not yet tested" in text,
                msg=str(doc.relative_to(REPO_ROOT)),
            )
            self.assertIn("10 fields", text, msg=str(doc.relative_to(REPO_ROOT)))

    def test_main_readme_has_natural_language_dashboard_invocation(self) -> None:
        readme = _plain(SKILL_README.read_text(encoding="utf-8"))
        self.assertIn(
            '"create the row crop intelligence dashboard for the configured '
            'iowa grower across all 10 fields and validate all seven views"',
            readme,
        )
        self.assertIn(
            "data-pipeline/apps/row-crop-intelligence/guide.md",
            readme,
        )


class SkillAppCompatibilityTests(unittest.TestCase):
    def test_app_constants_and_views_match_skill_documentation(self) -> None:
        self.assertEqual(GROWER_SLUG, "ia-grower")
        self.assertEqual(FARM_SLUG, "iowa-demo-farm")
        self.assertEqual(FARM_DISPLAY_NAME, "Iowa Demo Farm")
        self.assertEqual(EXPECTED_FIELDS, tuple(f"ia-r{i}" for i in range(1, 11)))
        self.assertEqual(
            DASHBOARD_VIEWS,
            (
                "Overview",
                "Field Map",
                "Season Story",
                "Weather",
                "Soil & Sustainability",
                "Rotation & Crops",
                "Data Quality",
            ),
        )

        guide = _plain(GUIDE.read_text(encoding="utf-8"))
        readme = _plain(APP_README.read_text(encoding="utf-8"))
        for doc_text in (guide, readme):
            for view in DASHBOARD_VIEWS:
                self.assertIn(view.lower(), doc_text)
            self.assertIn(GROWER_SLUG, doc_text)
            self.assertIn(FARM_SLUG, doc_text)
            self.assertIn(FARM_DISPLAY_NAME.lower(), doc_text)
            self.assertIn("ia-r1 through ia-r10", doc_text)
            self.assertIn("10 fields", doc_text)

    def test_iowa_demo_farm_startup_is_grower_scoped_and_read_only(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            build_phase5_fixture_runtime(base)
            before = {
                str(path.relative_to(base)): (
                    path.stat().st_size,
                    path.stat().st_mtime_ns,
                )
                for path in base.rglob("*")
                if path.is_file()
            }
            clear_caches()
            try:
                with patch.dict(
                    os.environ,
                    {"DATA_PIPELINE_DATA_ROOT": str(base)},
                ):
                    at = AppTest.from_file(
                        str(APP_DIR / "app.py"), default_timeout=90
                    ).run()
                    self.assertEqual(len(at.exception), 0)
                    self.assertEqual(len(at.error), 0)
                    self.assertEqual(at.radio[0].options, list(DASHBOARD_VIEWS))

                    selectboxes = {
                        item.label: item for item in at.sidebar.selectbox
                    }
                    self.assertEqual(
                        list(selectboxes),
                        ["Farm", "Field", "Growing-season year"],
                    )
                    self.assertEqual(
                        selectboxes["Farm"].options,
                        [FARM_DISPLAY_NAME],
                    )
                    field_options = selectboxes["Field"].options
                    self.assertEqual(len(field_options), 10)
                    for field_id in EXPECTED_FIELDS:
                        self.assertTrue(
                            any(
                                option == field_id
                                or option.startswith(f"{field_id} ")
                                for option in field_options
                            ),
                            msg=field_id,
                        )

                    selection = at.session_state["dashboard_selection"]
                    self.assertEqual(
                        (
                            selection.farm_name,
                            selection.field_id,
                            selection.year,
                        ),
                        (FARM_DISPLAY_NAME, DEFAULT_FIELD_ID, DEFAULT_GROWING_YEAR),
                    )

                    at.radio[0].set_value("Field Map").run()
                    at.radio[0].set_value("Data Quality").run()
                    self.assertEqual(len(at.exception), 0)
                    self.assertEqual(len(at.error), 0)
                    rendered_text = "\n".join(
                        str(item.value)
                        for collection in (
                            at.subheader,
                            at.markdown,
                            at.caption,
                        )
                        for item in collection
                        if getattr(item, "value", None) is not None
                    )
                    self.assertIn(
                        "coverage, not accuracy",
                        _plain(rendered_text),
                    )
            finally:
                clear_caches()

            after = {
                str(path.relative_to(base)): (
                    path.stat().st_size,
                    path.stat().st_mtime_ns,
                )
                for path in base.rglob("*")
                if path.is_file()
            }
            self.assertEqual(after, before)


if __name__ == "__main__":
    unittest.main()
