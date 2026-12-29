"""从可信本机快照恢复到全新目录，保留当前运行库。"""

import argparse
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

from bridge import HOME
import anima_cards


def recover(snapshot, destination):
    """检查来源和完整性，恢复后暂停所有未结束任务，防止重放。"""
    if snapshot.resolve().parent != (HOME / "backup").resolve() or snapshot.suffix != ".sqlite":
        raise ValueError("必须选择本机绘序备份目录中的快照")
    destination.mkdir(parents=True, exist_ok=False)
    with closing(sqlite3.connect(snapshot.as_uri() + "?mode=ro", uri=True)) as src:
        if src.execute("pragma integrity_check").fetchone()[0] != "ok":
            raise ValueError("损坏的快照")
        with closing(sqlite3.connect(destination / "studio.sqlite")) as target:
            src.backup(target)
            target.execute("update jobs set state='暂停' where state='排队'")
            target.execute("update jobs set state='待核对' where state in ('运行','提交中')")
            target.commit()
    shutil.copyfile(HOME / "mapping.json", destination / "mapping.json")
    metadata = anima_cards.read_json(snapshot.with_suffix(".anima-cards.json"), {})
    for name in ("anima-card-layout.json", "anima-card-references.json", "krea-card-layout.json"):
        if name in metadata:
            anima_cards.atomic_json(destination / name, metadata[name])



if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    recover(args.snapshot.resolve(), args.destination)
