"""ID 검사의 공통 로직 — notes/FEATURE_MAP.md와 테스트 주석의 ID를 맞춰 본다(규칙: CLAUDE.md 「ID 규칙」).

앱마다 자기 테스트 폴더만 본다(catalog는 test_2_ids.py, reservations는 test_3_ids.py).
매핑에서 테스트 칸이 빈 행(아직 테스트를 만들기 전인 기능)은 건너뛴다.
"""

import ast
import re
from collections import Counter

from django.conf import settings
from django.test import SimpleTestCase

DOMAINS = "CATALOG|PRICING|PICKUP|COMMON"
FEATURE_ID = re.compile(rf"F-({DOMAINS})-(\d{{3}})")
TEST_ID = re.compile(rf"T-({DOMAINS})-(\d{{3}})-(FUNC|REG|INT|PERF)-(\d{{3}})")
ENTRY = re.compile(r"([^\s<>]+) → `([\w.]+)`")  # <br>로 이은 둘째 항목에서 ID만 읽는다
ANY_ID = re.compile(r"\b[FT]-[A-Z]+-[\w-]+")
TEST_FILE = re.compile(r"test_\d+_(features|problem)\.py")


def map_rows():
    """[(기능 ID, 테스트 칸, 검증 기준 번호)] — 테스트 칸이 빈 행은 뺀다."""
    text = (settings.BASE_DIR / "notes" / "FEATURE_MAP.md").read_text(encoding="utf-8")
    rows, inside = [], False
    for line in text.splitlines():
        if not line.startswith("|"):
            inside = False
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if cells[0] == "기능 ID":
            inside = True
        elif inside and len(cells) == 5 and set(cells[0]) != {"-"} and cells[3]:
            rows.append((cells[0], cells[3], cells[4]))
    return rows


def source_tests(app):
    """{테스트 라벨: 바로 위 주석 한 줄} — 이름 규칙의 회귀 · 재현 파일에 있는 테스트."""
    found = {}
    for file in sorted((settings.BASE_DIR / app / "tests").glob("test_*.py")):
        if not TEST_FILE.fullmatch(file.name):
            continue
        source = file.read_text(encoding="utf-8")
        lines = source.splitlines()
        for node in ast.parse(source).body:
            if not isinstance(node, ast.ClassDef):
                continue
            for item in node.body:
                if isinstance(item, ast.FunctionDef) and item.name.startswith("test_"):
                    first = min([item.lineno, *(d.lineno for d in item.decorator_list)])
                    above = lines[first - 2].strip()
                    label = f"{app}.tests.{file.stem}.{node.name}.{item.name}"
                    found[label] = above if above.startswith("#") else ""
    return found


class IdCheck(SimpleTestCase):
    """app만 정해서 상속한다."""

    app = None

    def setUp(self):
        if self.app is None:
            self.skipTest("상속해서 쓴다")

    def entries(self):
        """이 앱의 테스트를 가리키는 [(기능 ID, 테스트 ID, 라벨, 검증 기준 번호)]."""
        return [
            (feature, test_id, label, number)
            for feature, cell, number in map_rows()
            for test_id, label in ENTRY.findall(cell)
            if label.startswith(f"{self.app}.")
        ]

    def test_id_format(self):
        wrong = [feature for feature, _, _ in map_rows() if not FEATURE_ID.fullmatch(feature)]
        for feature, cell, _ in map_rows():
            parts = cell.split("<br>")
            wrong += [f"{feature}의 테스트 칸: {part}" for part in parts if not ENTRY.fullmatch(part.strip())]
            for test_id, _ in ENTRY.findall(cell):
                match, owner = TEST_ID.fullmatch(test_id), FEATURE_ID.fullmatch(feature)
                if not match or not owner or match.group(1, 2) != owner.group(1, 2):
                    wrong.append(f"{feature} → {test_id}")
        self.assertEqual(wrong, [], "ID 형식이 틀렸거나 기능 ID와 테스트 ID가 맞지 않는다")

    def test_id_unique(self):
        ids = [feature for feature, _, _ in map_rows()]
        ids += [test_id for _, cell, _ in map_rows() for test_id, _ in ENTRY.findall(cell)]
        self.assertEqual([i for i, n in Counter(ids).items() if n > 1], [], "중복된 ID가 있다")

    def test_id_map_matches_comments(self):
        comments = source_tests(self.app)
        wrong = []
        for feature, test_id, label, number in self.entries():
            if label not in comments:
                wrong.append(f"매핑에만 있는 테스트: {label}")
                continue
            if sorted(ANY_ID.findall(comments[label])) != sorted([feature, test_id]):
                wrong.append(f"{label}: 주석의 ID가 매핑({feature} · {test_id})과 다르다")
            if label.rsplit(".", 1)[-1].split("_")[1].upper() != number:
                wrong.append(f"{label}: 검증 기준 번호가 매핑({number})과 다르다")
        mapped = {label for _, _, label, _ in self.entries()}
        wrong += [f"매핑에 없는 테스트: {label}" for label in comments if label not in mapped]
        self.assertEqual(wrong, [], "매핑과 테스트 주석이 어긋난다")
