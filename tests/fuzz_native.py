# Breaks real programs in random ways, and checks that both versions of Naga say the same about them
# python -m tests.fuzz_native [seconds] [seed]
import json
import os
import random
import re
import subprocess
import sys
import tempfile
import time

from naga.compile import compile_source
from naga.errors import NagaError
from tests.test_11_native import ROOT, programs


def main(seconds=25, seed=1):
    dice = random.Random(seed)
    good = []
    for text in programs():
        try:
            compile_source(text, ROOT / "examples")
            good.append(re.findall(r"\w+|\s+|.", text, re.S))
        except NagaError:
            pass
    pieces = [piece for words in good for piece in words]
    texts, wanted = [], []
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
            answer = ["ok", compile_source(text, ROOT / "examples")[1]]
        except NagaError as problem:
            answer = ["error", str(problem)]
        texts.append(text)
        wanted.append(answer)
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, "programs.json")
        with open(path, "w", encoding="utf-8") as file:
            json.dump(texts, file)
        environment = {**os.environ, "NAGA_BATCH": path, "NAGA_FOLDER": str(ROOT / "examples")}
        subprocess.run(["go", "test", "-count=1", "-run", "TestBatch", "./cmd/naga"], cwd=ROOT, env=environment, check=True)
        with open(path + ".out", encoding="utf-8") as file:
            found = json.load(file)
    wrong = [(text, a, b) for text, a, b in zip(texts, wanted, found) if a != b]
    print(f"{len(texts)} programs, {sum(a[0] == 'ok' for a in wanted)} of them fine, {len(wrong)} with different answers")
    for text, a, b in wrong[:8]:
        print("-----", ascii(text[-400:]), "\npython:", a[0], ascii(a[1][-200:]), "\nnative:", b[0], ascii(b[1][-200:]))
    return bool(wrong)


if __name__ == "__main__":
    sys.exit(main(*map(int, sys.argv[1:])))
