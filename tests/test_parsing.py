from brisage.parsing import Purchase, merge_purchases, parse_purchase_line, parse_purchases

SAMPLE = """\
[00:04] 1 x [Graine de Sésame] (86 kamas)
[00:04] 10 x [Graine de Sésame] (848 kamas)
[00:04] 100 x [Os de Chafer] (441 kamas)
[00:04] 100 x [Corne de Boufton] (2 800 kamas)
[00:05] 10 x [Bougie du Mineur Sombre] (14 767 kamas)
[00:06] Aide : écrivez /help pour la liste des commandes
"""


def test_parse_sample():
    purchases = parse_purchases(SAMPLE)
    assert len(purchases) == 5
    assert purchases[3] == Purchase(100, "Corne de Boufton", 2800, "00:04")
    assert sum(p.price for p in purchases) == 18_942


def test_thousands_separators():
    for sep in (" ", "\u00a0", "\u202f"):
        p = parse_purchase_line(f"[12:30] 1{sep}000 x [Laine] (1{sep}234{sep}567 kamas)")
        assert (p.quantity, p.price) == (1000, 1_234_567)


def test_ocr_variants():
    assert parse_purchase_line("[00:04]10 × [Os] ( 441 kamas )").price == 441
    assert parse_purchase_line("10 x [Os] (441 kamas)").time is None
    assert parse_purchase_line("[O0:05] 10 x [Os] (441 kamas)").time == "00:05"
    assert parse_purchase_line("[ОO:O4] 10 x [Os] (441 kamas)").time == "00:04"


def test_non_purchase():
    assert parse_purchase_line("[00:06] Aide : écrivez /help") is None


def test_chat_message_quoting_an_item_is_ignored():
    chat = """\
[00:04] 100 x [Os de Chafer] (441 kamas)
[00:05] Bouftou : qui vend 10 x [Os de Chafer] (400 kamas) ?
[00:05] (Commerce) Vends 1 x [Gelano] (90 000 kamas)
[Bouftou] 10 x [Os de Chafer] (400 kamas)
[00:05] 100 x [Corne de Boufton] (2 800 kamas)
"""
    assert [p.name for p in parse_purchases(chat)] == ["Os de Chafer", "Corne de Boufton"]
    # Bordure de fenêtre lue par l'OCR avant l'heure.
    assert parse_purchase_line("| [00:04] 1 x [Os] (86 kamas)").price == 86


A, B, C, D, E = parse_purchases(SAMPLE)


def test_merge_overlapping_screenshots():
    # Capture du haut puis du bas, deux lignes en commun.
    assert merge_purchases([A, B, C], [B, C, D, E]) == ([A, B, C, D, E], 2)
    # Chat remonté : la nouvelle capture est au-dessus.
    assert merge_purchases([C, D, E], [A, B, C]) == ([A, B, C, D, E], 2)
    # Même capture collée deux fois, ou capture entièrement contenue.
    assert merge_purchases([A, B, C, D], [B, C]) == ([A, B, C, D], 0)
    # Pas de chevauchement : tout est ajouté.
    assert merge_purchases([A, B], [D, E]) == ([A, B, D, E], 2)
    assert merge_purchases([], [A, B]) == ([A, B], 2)


def test_merge_tolerates_ocr_variations_and_keeps_real_repeats():
    misread = Purchase(10, "Groine de Sésame", 848, "00:04")
    assert merge_purchases([A, B], [misread, C]) == ([A, B, C], 1)
    # Même lot acheté deux fois de suite : la seconde ligne n'est pas un doublon.
    assert merge_purchases([A, C], [C, C, D]) == ([A, C, C, D], 2)
    # Même quantité et prix mais autre heure : achat distinct.
    later = Purchase(C.quantity, C.name, C.price, "00:09")
    assert merge_purchases([A, C], [later]) == ([A, C, later], 1)
