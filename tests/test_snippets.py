"""Choosing and showing the parts of a project that a task is about."""
from modai.core import snippets

CART = '''import json

TAX = 0.2


class Cart:
    def add_item(self, name, price):
        self.items.append((name, price))

    def total_price(self):
        """Sum of all prices with tax."""
        return sum(p for _, p in self.items) * (1 + TAX)


def load(path):
    return json.loads(open(path).read())
'''
LOGIN = '''export function openSession(user) {
  return store.create(user);
}

const closeSession = (id) => {
  store.remove(id);
};
'''


def write(root, **files):
    for name, text in files.items():
        path = root / name.replace("__", "/").replace("_py", ".py").replace("_js", ".js")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)


def test_method_that_matches_comes_first():
    files = {"shop/cart.py": CART, "web/login.js": LOGIN}
    path, first, last = snippets.select(files, "The total price ignores the tax", 4000)[0]
    assert path == "shop/cart.py" and "def total_price" in "\n".join(CART.splitlines()[first-1:last])
    path, first, _ = snippets.select(files, "Close the session when the user leaves", 4000)[0]
    assert (path, first) == ("web/login.js", 5)


def test_blocks_cover_every_line_with_code_once():
    for name, text in (("a.py", CART), ("a.js", LOGIN), ("broken.py", "def x(:\n  1\n")):
        seen = [n for first, last, _ in snippets.blocks(name, text) for n in range(first, last + 1)]
        assert len(seen) == len(set(seen))
        assert {i for i, line in enumerate(text.splitlines(), 1) if line.strip()} <= set(seen)


def test_long_function_is_ranked_in_parts():
    text = "def big():\n" + "".join(f"    value_{i} = {i}\n" for i in range(300)) + "    return invoice\n"
    chosen = snippets.select({"big.py": text}, "invoice", 3000)
    assert chosen and all(last - first < 90 for _, first, last in chosen) and chosen[0][2] == 302


def test_place_of_a_failing_test_wins_over_words():
    chosen = snippets.select({"shop/cart.py": CART}, "total price tax", 4000, sites=[("shop/cart.py", 16)])
    assert chosen[0][1] <= 16 <= chosen[0][2]


def test_room_is_a_hard_limit_and_no_match_shows_nothing():
    files = {f"m{i}.py": CART for i in range(40)}
    text = snippets.render(files, snippets.select(files, "total price", 2000))
    assert 0 < len(text) < 2000 + 40 * 40
    assert snippets.select(files, "zebra", 2000) == [] and snippets.select({}, "zebra", 2000) == []


def test_private_files_links_and_tests_stay_out(tmp_path):
    root = tmp_path / "p"
    write(root, shop__cart_py=CART, tests__test_cart_py=CART, node_modules__x_js=LOGIN)
    (tmp_path / "outside.py").write_text(CART)
    (root / "link.py").symlink_to(tmp_path / "outside.py")
    (root / ".env.py").write_text("SECRET=1")
    assert list(snippets.gather(root, "strict")) == ["shop/cart.py"]
    assert "tests/test_cart.py" in snippets.gather(root, "strict", tests=True)


def test_text_has_line_numbers(tmp_path):
    write(tmp_path, shop__cart_py=CART)
    text, chosen = snippets.brief(tmp_path, "total price", 4000, "guarded")
    assert "--- shop/cart.py (16 lines) ---" in text and "  10     def total_price(self):" in text and chosen


def test_model_gets_the_parts_before_the_task_in_their_own_message(tmp_path):
    from modai.core.harness import CodingHarness
    from modai.models.fake import ScriptedRuntime

    def messages(task, room):
        harness = CodingHarness(runtime=ScriptedRuntime([]), workspace=tmp_path, run_dir=tmp_path / ".run", task=task,
                                retry_backoff_seconds=0)
        harness.snippet_room = room
        return [str(m["content"]) for m in harness._initial_messages()]

    write(tmp_path, shop__cart_py=CART, web__login_js=LOGIN)
    task = "The total price in the cart must round to two digits"
    shown = messages(task, 6000)
    code = next(i for i, text in enumerate(shown) if text.startswith("Parts of this project"))
    assert "def total_price" in shown[code] and "OBJECTIVE" not in shown[code]
    assert code < next(i for i, text in enumerate(shown) if text.startswith("OBJECTIVE"))
    # A file that is shown as a whole is not shown twice, and other models keep their short prompt.
    assert "shop/cart.py (" not in "\n".join(messages(task + " in shop/cart.py", 6000))
    assert "Parts of this project" not in "\n".join(messages(task, 0))
