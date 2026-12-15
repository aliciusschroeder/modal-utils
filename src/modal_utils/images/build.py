from concurrent.futures import ThreadPoolExecutor, as_completed

import modal

from .registry import image_registry
from .types import ImageCollection

whole_coll = ImageCollection.from_registry(image_registry)


def print_overview(coll: ImageCollection):
    for item in coll.images:
        print(
            f"  - {item.name}"
            if item.depends_on is None
            else f"  - {item.name} (depends on: {item.depends_on})"
        )

    print()


def build_all(coll: ImageCollection, max_workers: int = 64):
    from tqdm import tqdm

    num_tasks = len(coll.images)
    executor = ThreadPoolExecutor(max_workers=max_workers)
    pbar = tqdm(total=num_tasks, desc="Processing", unit="task")
    results: list[tuple[str, str]] = []
    stage = 1

    def _build(name: str) -> tuple[str, str]:
        import subprocess

        app_name = f"imgb-{name}"
        app = modal.App.lookup(app_name, create_if_missing=True)
        res = coll.build_item(name, app)
        subprocess.run(
            ["modal", "app", "stop", app_name], check=False, capture_output=True
        )
        return res

    while True:
        builds = []
        bb = coll.get_buildable_names()
        print(f"\n\nStage {stage} - Buildable images:", ", ".join(bb))
        print()

        for name in bb:
            builds.append(executor.submit(_build, name))
        for build in as_completed(builds):
            res = build.result()
            print(f"Built image: {res[0]} with ID: {res[1]}")
            results.append(res)
            pbar.update(1)
        if not bb:
            break
        stage += 1

    pbar.close()
    return results


def print_results(results: list[tuple[str, str]]):
    print(f"\n\n{'=' * 35} Results {'=' * 35}\n")
    names: list[str] = []
    outcomes: list[str] = []
    for res in results:
        names.append(res[0])
        outcomes.append(res[1])
    max_name_len = max(len(n) for n in names)
    for name, outcome in zip(names, outcomes):
        print(f"{name.ljust(max_name_len)} : {outcome}")
    print(f"{'=' * 79}")
