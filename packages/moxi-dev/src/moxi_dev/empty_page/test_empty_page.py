"""`moxi-dev shots`' look at modules' pages on an empty shell: one render test that shoots
each page `--ui-shot-pages` names, `<module>` or `<module>:<route>`, on a shell of every
module this environment has, with nothing seeded under its home.

`moxi-dev shots` runs it, by its path, for a changed module that has no render test of
its own, and marks its pages `data = "empty"` in the index. It is not one of moxi-dev's
own tests: its suite collects only `tests/`. Its folder is no package, so importing
moxi-dev's modules never imports it, nor pytest through it.
"""

from __future__ import annotations

import pytest


@pytest.mark.render
def test_each_named_page_on_an_empty_shell(ui_shell, ui_contexts, ui_render, pytestconfig):
    names = [name.strip() for name in pytestconfig.getoption("--ui-shot-pages").split(",")
             if name.strip()]
    if not names:
        pytest.skip("--ui-shot-pages names no page")
    page = ui_contexts(ui_shell).pages[0]
    for name in names:
        module, _, route = name.partition(":")
        ui_render(page, module=module, route=route, fixed_text=True)
