import sys
from pathlib import Path

import pytest

from brisage.parsing import parse_purchases

FIXTURE = Path(__file__).parent / "fixtures" / "chat_achats.png"

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="Apple Vision requis")


def test_ocr_chat_screenshot():
    from brisage.ocr import ocr_file

    purchases = parse_purchases(ocr_file(str(FIXTURE)))
    assert [(p.quantity, p.price) for p in purchases] == [
        (1, 86),
        (10, 848),
        (100, 441),
        (100, 2800),
        (10, 14767),
    ]
    assert sum(p.price for p in purchases) == 18_942
