from app.analytics.screener import magic_formula_ranks


def test_magic_formula_suma_las_dos_posiciones() -> None:
    # earnings yield: B > A > C; retorno sobre capital: A > C > B.
    ranks = magic_formula_ranks({"A": (0.08, 0.40), "B": (0.10, 0.10), "C": (0.05, 0.30)})

    # A: 2 + 1 = 3; B: 1 + 3 = 4; C: 3 + 2 = 5.
    assert ranks == {"A": 1, "B": 2, "C": 3}


def test_magic_formula_empates() -> None:
    # A y B suman 3; gana el de mayor earnings yield (B).
    ranks = magic_formula_ranks({"A": (0.05, 0.50), "B": (0.10, 0.20), "C": (0.01, 0.01)})
    assert ranks == {"B": 1, "A": 2, "C": 3}
    assert magic_formula_ranks({}) == {}
    # Valores iguales comparten posición antes de sumar; el ticker rompe el empate final.
    assert magic_formula_ranks({"X": (0.1, 0.2), "W": (0.1, 0.2)}) == {"W": 1, "X": 2}
