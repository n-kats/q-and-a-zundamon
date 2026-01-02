from app.rendering.tex_beamer import tex_escape


def test_tex_escape_specials() -> None:
    s = r"\%_#${}~^&"
    out = tex_escape(s)
    # Ensure key specials were escaped (not exhaustive, but catches regressions).
    assert r"\textbackslash{}" in out
    assert r"\%" in out
    assert r"\_" in out
    assert r"\#" in out
    assert r"\$" in out
    assert r"\{" in out
    assert r"\}" in out
    assert r"\textasciitilde{}" in out
    assert r"\textasciicircum{}" in out
    assert r"\&" in out

