# Breaks real programs in random ways, and checks that both versions of Naga say the same about them
# python -m tests.fuzz_native [seconds] [seed]
import random
import re
import sys
import tempfile
import time
from pathlib import Path

from naga.compile import compile_pages, compile_source
from naga.errors import NagaError
from tests.test_11_native import ROOT, batch, programs
from tests.test_20_more_everyday import MISTAKES, SAME
from tests.test_22_pages import MISTAKES as PAGE_MISTAKES
from tests.test_22_pages import SHOP
from tests.test_24_tests import MISTAKES as TEST_MISTAKES
from tests.test_24_tests import TESTED

ROUND = 6000  # programs at a time, because keeping the output of all of them takes gigabytes


def main(seconds=25, seed=1):
    dice = random.Random(seed)
    good = []
    newer = [text.replace("say(", "show(") for text, _ in SAME] + [text for text, _, _ in [*MISTAKES, *PAGE_MISTAKES, *TEST_MISTAKES]] + [SHOP, TESTED] * 10
    for text in [*programs(), *newer]:
        try:
            compile_source(text, ROOT / "examples")
            good.append(re.findall(r"\w+|\s+|.", text, re.S))
        except NagaError:
            pass
    pieces = [piece for words in good for piece in words]
    texts, wanted, wrong = [], [], []
    total = fine = 0

    def compare():
        nonlocal total, fine
        with tempfile.TemporaryDirectory() as folder:
            found = batch(texts, Path(folder))
        wrong.extend((text, a, b) for text, a, b in zip(texts, wanted, found) if a != b)
        total += len(texts)
        fine += sum(a[0] == "ok" for a in wanted)
        texts.clear()
        wanted.clear()

    end = time.time() + seconds
    while time.time() < end:
        words = list(dice.choice(good))
        for _ in range(dice.randint(1, 4)):
            i = dice.randrange(len(words) or 1)
            what = dice.random()
            if what < 0.4:
                del words[i : i + dice.randint(1, 3)]
            elif what < 0.9:
                words.insert(i, dice.choice(pieces))
            elif words:
                words[i] = words[i][::-1]
        text = "".join(words)
        try:
            answer = ["ok", "".join(compile_pages(text, ROOT / "examples")[1].values())]
        except NagaError as problem:
            answer = ["error", str(problem)]
        texts.append(text)
        wanted.append(answer)
        if len(texts) == ROUND:
            compare()
    compare()
    print(f"{total} programs, {fine} of them fine, {len(wrong)} with different answers")
    for text, a, b in wrong[:8]:
        print("-----", ascii(text[-400:]), "\npython:", a[0], ascii(a[1][-200:]), "\nnative:", b[0], ascii(b[1][-200:]))
    return bool(wrong)


if __name__ == "__main__":
    sys.exit(main(*map(int, sys.argv[1:])))
